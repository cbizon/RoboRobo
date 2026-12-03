"""``roborobo agent``: run a pull host's jobs on this machine.

    roborobo agent --host mac [--service URL] [--port-forward NS/SERVICE:PORT]
                   [--poll-seconds 30] [--once]

The service on Sterling can't reach the scientist's Mac, so the Mac asks it
for work (``roborobo.pull`` is the service's side). Every few seconds the
agent polls the service; each job it is handed runs here as on Hatteras:

    <workdir>/<program>/<experiment>/<UTC time>-<job>/
        code/, <tree>/   git checkouts at the recorded commits, fetched from
                         the service as bundles into <workdir>/git/<repo>.git
        in/              inputs ($ROBOROBO_IN)
        out/             outputs ($ROBOROBO_OUT)
        job.log          the command's output

While a job runs, each poll sends its small files (the host's ``fetch``
patterns) and log; when it ends, the agent sends how it ended, its CPU time
and the manifest of ``out/`` and ``job.log``. The run folder stays here.

Nothing is retried. A job that can't be set up (a checkout or an input
fails) is reported FAILED with the reason in its log. Stopping the agent
stops its jobs and reports them FAILED. A job the service thinks is running
but this agent isn't (it was stopped, or the Mac restarted) is reported as
it ended if it wrote its end, else FAILED.

It runs as the scientist, in RoboRobo's virtual environment, under
``caffeinate -i`` so the Mac doesn't idle-sleep while it is up. The token is
``ROBOROBO_AGENT_TOKEN``, or the Keychain item ``roborobo-agent`` for the
host's name (``security add-generic-password -s roborobo-agent -a mac -w``).
"""

from __future__ import annotations

import argparse
import base64
import fnmatch
import io
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

from roborobo import artifacts
from roborobo.cluster import THREAD_LIMITS

KEYCHAIN_SERVICE = "roborobo-agent"
STOP_GRACE_SECONDS = 30
LOG = "job.log"
STATE = "job.state.json"  # how the job ended, for a later agent if this one stops


def say(text: str) -> None:
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {text}", flush=True)


# --- talking to the service ------------------------------------------------------

class Refused(Exception):
    """The service answered, and said no."""


@dataclass
class Service:
    url: str
    host: str
    token: str

    def call(self, method: str, path: str, query: dict | None = None, body: bytes | None = None,
             headers: dict | None = None, timeout: float = 120) -> tuple[bytes, dict]:
        url = self.url.rstrip("/") + path + (f"?{urlencode(query)}" if query else "")
        req = urllib.request.Request(url, data=body, method=method, headers={
            "Authorization": f"Bearer {self.token}", "X-Roborobo-Host": self.host,
            **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                return response.read(), dict(response.headers)
        except urllib.error.HTTPError as error:
            raise Refused(f"{method} {path}: {error.code} {error.read().decode()}") from None

    def post(self, path: str, payload: dict) -> dict:
        data, _ = self.call("POST", path, body=json.dumps(payload).encode(),
                            headers={"Content-Type": "application/json"})
        return json.loads(data)


def keychain_token(host: str) -> str | None:
    if not shutil.which("security"):
        return None
    done = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN_SERVICE,
                           "-a", host, "-w"], capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else None


# --- a job --------------------------------------------------------------------------

@dataclass
class Run:
    """A job this agent is running: its process, and why it was stopped."""
    program: str
    job: dict
    host: dict                      # the host's settings, from the service
    proc: subprocess.Popen | None = None
    stopped_as: tuple[str, str] | None = None   # (state, note) when the agent stopped it
    final: dict | None = None       # the end report, once it has ended
    started: float = field(default_factory=time.monotonic)
    lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def key(self) -> tuple[str, str]:
        return self.program, self.job["job_id"]

    @property
    def run_dir(self) -> Path:
        return Path(self.job["run_dir"])

    def stop(self, state: str, note: str) -> None:
        with self.lock:
            if self.stopped_as is None:
                self.stopped_as = (state, note)
            proc = self.proc
        if proc is None or proc.returncode is not None:
            return
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        threading.Timer(STOP_GRACE_SECONDS, kill_group, [proc]).start()


def kill_group(proc: subprocess.Popen) -> None:
    if proc.returncode is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def git(*args: str) -> str:
    done = subprocess.run(["git", *args], capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def checkout(service: Service, run: Run, name: str, tree: dict) -> None:
    """Check out one tree at its commit, fetching the commit from the service
    if this machine doesn't have it."""
    bare = Path(run.host["workdir"]) / "git" / f"{Path(tree['repo']).name}.git"
    commit = tree["commit"]
    if not bare.exists():
        bare.parent.mkdir(parents=True, exist_ok=True)
        git("init", "-q", "--bare", str(bare))
    have = subprocess.run(["git", "-C", str(bare), "cat-file", "-e", f"{commit}^{{commit}}"],
                          capture_output=True).returncode == 0
    if not have:
        data, headers = service.call("GET", "/agent/bundle", {
            "program": run.program, "job": run.job["job_id"], "tree": name})
        ref = headers.get("X-Roborobo-Ref") or headers.get("x-roborobo-ref")
        path = bare / f"incoming-{run.job['job_id']}-{name}.bundle"
        path.write_bytes(data)
        try:
            git("-C", str(bare), "fetch", "-q", str(path), f"{ref}:refs/roborobo/{commit}")
        finally:
            path.unlink()
    else:
        git("-C", str(bare), "update-ref", f"refs/roborobo/{commit}", commit)
    dest = run.run_dir / name
    git("clone", "-q", "--shared", "--no-checkout", str(bare), str(dest))
    switch = ["-B", tree["branch"]] if tree.get("branch") else ["--detach"]
    git("-C", str(dest), "checkout", "-q", *switch, commit)


def provide_inputs(service: Service, run: Run) -> None:
    folder = run.run_dir / "in"
    folder.mkdir()
    for index, source in enumerate(run.job.get("input_sources", [])):
        if source["host"] == service.host:  # an earlier job's output, here: a copy
            origin, dest = Path(source["path"]), folder / source["name"]
            if origin.is_dir():
                shutil.copytree(origin, dest, symlinks=True)
            elif origin.is_file():
                shutil.copy2(origin, dest)
            else:
                raise RuntimeError(f"input {source['artifact_id']} isn't at {origin}")
            continue
        data, _ = service.call("GET", "/agent/input", {
            "program": run.program, "job": run.job["job_id"], "index": index}, timeout=600)
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            tar.extractall(folder, filter="data")


def parse_limit(text: str) -> int:
    """A Slurm-style time limit (``D-HH:MM:SS``, ``HH:MM:SS``, ``MM:SS``,
    ``MM``) in seconds."""
    days, _, rest = text.rpartition("-")
    parts = [int(p) for p in rest.split(":")]
    if len(parts) == 1:
        parts = [0, parts[0], 0]
    elif len(parts) == 2:
        parts = [0, *parts]
    hours, minutes, seconds = parts
    return ((int(days or 0) * 24 + hours) * 60 + minutes) * 60 + seconds


def clock(seconds: float) -> str:
    seconds = int(seconds)
    days, seconds = divmod(seconds, 86400)
    text = f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"
    return f"{days}-{text}" if days else text


def execute(run: Run, service: Service) -> dict:
    """Run the command; returns how it ended."""
    job, run_dir = run.job, run.run_dir
    cpus = job["limits"]["cpus"]
    env = {k: v for k, v in os.environ.items() if k != "ROBOROBO_AGENT_TOKEN"}
    env.update({name: str(cpus) for name in THREAD_LIMITS})
    env.update(run.host.get("env", {}))
    env.update({"ROBOROBO_PROGRAM": run.program, "ROBOROBO_EXPERIMENT": job["experiment_id"],
                "ROBOROBO_RUN": str(run_dir), "ROBOROBO_IN": str(run_dir / "in"),
                "ROBOROBO_OUT": str(run_dir / "out"),
                "ROBOROBO_JOB": f"{service.host}-{job['job_id']}"})
    (run_dir / "out").mkdir(exist_ok=True)
    limit = parse_limit(job["limits"]["time"])
    with (run_dir / LOG).open("ab") as log:
        with run.lock:
            if run.stopped_as:  # stopped before it started
                return {"state": run.stopped_as[0], "note": run.stopped_as[1]}
            run.proc = subprocess.Popen(["bash", "-c", shlex.join(job["command"])],
                                        cwd=run_dir / "code", env=env, stdin=subprocess.DEVNULL,
                                        stdout=log, stderr=subprocess.STDOUT,
                                        start_new_session=True)
        timer = threading.Timer(limit, run.stop, ["TIMEOUT", f"over its time limit of "
                                                              f"{job['limits']['time']}"])
        timer.daemon = True
        timer.start()
        _, status, usage = os.wait4(run.proc.pid, 0)
        timer.cancel()
    code = os.waitstatus_to_exitcode(status)
    run.proc.returncode = code
    state, note = run.stopped_as or ("COMPLETED" if code == 0 else "FAILED", None)
    return {"state": state, "note": note,
            "exit_code": f"{code}:0" if code >= 0 else f"0:{-code}",
            "elapsed": clock(time.monotonic() - run.started),
            "cpu_hours": round((usage.ru_utime + usage.ru_stime) / 3600, 4)}


def small_files(run_dir: Path, patterns: list[str], max_mb: int) -> tuple[dict, str | None]:
    """The files in out/ matching the fetch patterns, base64, by path in
    out/; none, and a problem, if they are over max_mb."""
    out = run_dir / "out"
    found = {}
    if out.is_dir():
        for path in sorted(out.rglob("*")):
            if path.is_file() and not path.is_symlink() and any(
                    fnmatch.fnmatch(path.name, p) for p in patterns):
                found[path.relative_to(out).as_posix()] = path
    size = sum(p.stat().st_size for p in found.values())
    if size > max_mb * 2**20:
        return {}, (f"its small files ({', '.join(patterns)}) come to {size // 2**20} MB, over "
                    f"fetch_max_mb={max_mb}; sent only the log. Narrow the job's outputs or the "
                    "host's fetch patterns")
    return {rel: base64.b64encode(p.read_bytes()).decode() for rel, p in found.items()}, None


def progress(run: Run) -> dict:
    """A report of what the job has written so far."""
    files, problem = small_files(run.run_dir, run.host["fetch"], run.host["fetch_max_mb"])
    log = run.run_dir / LOG
    payload = {"program": run.program, "job_id": run.job["job_id"], "state": "RUNNING",
               "files": files, "elapsed": clock(time.monotonic() - run.started),
               "log": base64.b64encode(log.read_bytes()).decode() if log.exists() else None}
    if problem:
        payload["mirror_problem"] = (f"{run.job['experiment_id']} job {run.job['job_id']}: "
                                     f"{problem}")
    return payload


def ended_report(run: Run, ending: dict) -> dict:
    """The end report: how it ended, its small files, log and manifest. Also
    written into the run folder, so a later agent can report it if this one
    can't."""
    (run.run_dir / STATE).write_text(json.dumps(ending))
    payload = {**progress(run), **{k: v for k, v in ending.items() if v is not None}}
    payload["manifest"] = artifacts.local_manifest(run.run_dir, ["out", LOG])
    return payload


def work(run: Run, service: Service, wake: threading.Event) -> None:
    """Set up and run one job, in its own thread; leaves the end report in
    ``run.final``."""
    try:
        try:
            if run.run_dir.exists():
                raise RuntimeError(f"{run.run_dir} already exists; a job never overwrites one")
            run.run_dir.mkdir(parents=True)
            for name, tree in run.job["trees"].items():
                checkout(service, run, name, tree)
            provide_inputs(service, run)
        except (RuntimeError, OSError, Refused, urllib.error.URLError, tarfile.TarError) as error:
            # Reported FAILED with the reason, never tried again.
            run.run_dir.mkdir(parents=True, exist_ok=True)
            with (run.run_dir / LOG).open("a") as log:
                log.write(f"roborobo agent: couldn't set up the job: {error}\n")
            ending = {"state": "FAILED", "note": f"couldn't set up the job: {error}"}
        else:
            ending = execute(run, service)
        run.final = ended_report(run, ending)
    finally:
        wake.set()


def settle(service: Service, program: str, job: dict) -> dict:
    """The end report of a job the service thinks this agent is running, but
    it isn't: as the job wrote its end, or FAILED."""
    run_dir = Path(job["run_dir"])
    state_file = run_dir / STATE
    if state_file.exists():
        ending = json.loads(state_file.read_text())
    else:
        ending = {"state": "FAILED", "note": f"{service.host}'s agent stopped or restarted "
                                             "while the job ran"}
    payload = {"program": program, "job_id": job["job_id"],
               **{k: v for k, v in ending.items() if v is not None}}
    if run_dir.exists():
        payload["manifest"] = artifacts.local_manifest(run_dir, ["out", LOG])
        if (run_dir / LOG).exists():
            payload["log"] = base64.b64encode((run_dir / LOG).read_bytes()).decode()
    return payload


def send_fetch(service: Service, request: dict) -> None:
    """Answer a ``program fetch``: a gzipped tar of the part asked for."""
    path, name = Path(request["path"]), Path(request["dest"]).name
    query = {"program": request["program"], "request": request["id"]}
    error = None
    if not path.exists():
        error = f"{path} doesn't exist on {service.host}"
    else:
        size = (sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
                if path.is_dir() else path.stat().st_size)
        if size > request["max_mb"] * 2**20:
            error = (f"{path} is {size // 2**20} MB, over the limit of {request['max_mb']} MB; "
                     "fetch a part of it, or pass --max-mb")
    if error:
        service.call("POST", "/agent/deliver", query, body=b"", headers={"X-Roborobo-Error": error})
        say(f"fetch {request['artifact_id']}: {error}")
        return
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        tar.add(path, arcname=name)
    service.call("POST", "/agent/deliver", query, body=buffer.getvalue(),
                 headers={"Content-Type": "application/gzip"}, timeout=600)
    say(f"sent {request['artifact_id']} {path} for program fetch")


# --- the loop ----------------------------------------------------------------------------

def port_forward(spec: str, local_port: int) -> subprocess.Popen:
    """``kubectl port-forward`` to the service's API: NAMESPACE/SERVICE:PORT."""
    target, _, remote = spec.rpartition(":")
    namespace, _, name = target.partition("/")
    if not (namespace and name and remote.isdigit()):
        raise SystemExit(f"--port-forward {spec!r}: give NAMESPACE/SERVICE:PORT, "
                         "e.g. bizon/roborobo-api:8081")
    proc = subprocess.Popen(["kubectl", "port-forward", "-n", namespace, f"svc/{name}",
                             f"{local_port}:{remote}"], stdout=subprocess.DEVNULL)
    time.sleep(3)
    return proc


def stay_awake() -> None:
    """Keep the Mac from idle-sleeping while this process lives."""
    if shutil.which("caffeinate"):
        subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
    else:
        say("caffeinate isn't here; this machine may sleep with jobs queued")


def deliver(service: Service, reports: list[dict]) -> list[dict]:
    """Send end reports; returns the ones the service couldn't be reached for."""
    left = []
    for payload in reports:
        name = f"{payload['program']} job {service.host}-{payload['job_id']}"
        try:
            service.post("/agent/report", payload)
            say(f"{name} ended {payload['state']}" + (f": {payload['note']}"
                                                       if payload.get("note") else ""))
        except Refused as error:  # the service won't take it: say so, don't resend
            say(f"the service refused the end of {name}: {error}")
        except (urllib.error.URLError, OSError) as error:
            say(f"couldn't reach the service to report {name} ({error}); trying again")
            left.append(payload)
    return left


def loop(service: Service, poll_seconds: float, once: bool,
         forward: str | None) -> None:
    runs: dict[tuple[str, str], Run] = {}
    pending: list[dict] = []
    wake = threading.Event()
    tunnel = None
    local_port = int(service.url.rsplit(":", 1)[-1].split("/")[0]) if forward else 0
    try:
        while True:
            if forward and (tunnel is None or tunnel.poll() is not None):
                if tunnel is not None:
                    say(f"kubectl port-forward exited ({tunnel.returncode}); starting it again")
                tunnel = port_forward(forward, local_port)
            for key, run in list(runs.items()):
                if run.final is not None:
                    pending.append(run.final)
                    del runs[key]
            pending = deliver(service, pending)
            try:
                for run in runs.values():
                    if service.post("/agent/report", progress(run)).get("cancel"):
                        run.stop("CANCELLED", "cancelled with program cancel")
                # Ended jobs whose report hasn't got through yet are still ours.
                ours = [*map(list, runs), *([p["program"], p["job_id"]] for p in pending)]
                answer = service.post("/agent/poll", {"running": ours})
            except (urllib.error.URLError, OSError) as error:
                say(f"couldn't reach the service at {service.url} ({error}); trying again")
                wake.wait(poll_seconds)
                wake.clear()
                continue
            for orphan in answer["orphans"]:
                pending.append(settle(service, orphan["program"], orphan["job"]))
            for program, job_id in answer["cancel"]:
                if (program, job_id) in runs:
                    runs[(program, job_id)].stop("CANCELLED", "cancelled with program cancel")
            for item in answer["jobs"]:
                run = Run(item["program"], item["job"], item["host"])
                runs[run.key] = run
                say(f"{run.program} job {service.host}-{run.job['job_id']} "
                    f"({run.job['experiment_id']}): {shlex.join(run.job['command'])}")
                threading.Thread(target=work, args=(run, service, wake), daemon=True).start()
            for request in answer["fetches"]:
                send_fetch(service, request)
            if once and not runs and not pending and not answer["jobs"] and not answer["orphans"]:
                return
            wake.wait(poll_seconds)
            wake.clear()
    except KeyboardInterrupt:
        say(f"stopping; {len(runs)} job(s) running are stopped and reported FAILED")
        for run in runs.values():
            run.stop("FAILED", f"{service.host}'s agent was stopped while the job ran")
        while any(run.final is None for run in runs.values()):
            time.sleep(0.2)
        left = deliver(service, pending + [run.final for run in runs.values()])
        if left:
            say(f"{len(left)} end report(s) not delivered; the next agent reports them from "
                "the run folders")
    finally:
        if tunnel is not None and tunnel.poll() is None:
            tunnel.terminate()


def interrupt(signum, frame):
    raise KeyboardInterrupt


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="roborobo")
    sub = ap.add_subparsers(dest="command", required=True)
    ag = sub.add_parser("agent", help="run a pull host's jobs on this machine")
    ag.add_argument("--host", required=True, help="this machine's name in program.toml [hosts]")
    ag.add_argument("--service", default="http://localhost:18081",
                    help="the service's API (default: a port-forward on 18081)")
    ag.add_argument("--port-forward", metavar="NS/SERVICE:PORT",
                    help="run `kubectl port-forward` to it, e.g. bizon/roborobo-api:8081, "
                         "and start it again if it drops")
    ag.add_argument("--poll-seconds", type=float, default=30)
    ag.add_argument("--once", action="store_true",
                    help="stop once nothing is queued, running or unreported")
    args = ap.parse_args(argv)
    token = os.environ.get("ROBOROBO_AGENT_TOKEN") or keychain_token(args.host)
    if not token:
        raise SystemExit(f"no agent token: set ROBOROBO_AGENT_TOKEN, or add it to the Keychain "
                         f"with `security add-generic-password -s {KEYCHAIN_SERVICE} "
                         f"-a {args.host} -w`")
    signal.signal(signal.SIGTERM, interrupt)
    stay_awake()
    service = Service(args.service, args.host, token)
    say(f"agent for {args.host}, asking {args.service} every {args.poll_seconds:g} s")
    loop(service, args.poll_seconds, args.once, args.port_forward)


if __name__ == "__main__":
    main()
