"""Jobs on a ``pull`` host: a machine the service can't reach, which asks for
its jobs (the scientist's Mac, running ``roborobo agent``; see
``roborobo.agent``).

The service side of it, in four parts:

- ``program submit --host mac`` checks the job as for Slurm and queues it
  (``queue``): a job file in ``<data_dir>/jobs/`` in state ``QUEUED``,
  holding the commits of every tree, the inputs and the command.
- The agent polls the service (``poll``, behind ``service_api``): it is
  handed the queued jobs, which become ``RUNNING``, and the requests it has
  to answer (cancellations, ``program fetch``). Each poll is written down,
  so ``program jobs`` and the dashboard can say when the agent was last
  heard from, and that queued jobs wait while it is away.
- The agent fetches each tree's commit as a git bundle (``bundle``) and
  inputs held by the service as a tar (``input_tar``), runs the job, and
  reports (``report``): its state, CPU time, the manifest of its run folder
  (made on the Mac) and the small files matching the host's ``fetch``
  patterns, which go into the mirror as Slurm jobs' do.
- ``program jobs`` (``collect``) records a job the agent reported ended
  exactly as a Slurm job: its run folder, which stays on the Mac, becomes an
  artifact with the agent's manifest, and its job record goes in
  ``evidence/``.

Outputs stay on the Mac. The Sterling volume is nearly full, and lines
mostly need the small files, which they have in the mirror. Anything else is
copied with ``program fetch``, which asks the agent for it and waits: if
the agent doesn't answer, the fetch fails and says when it was last seen.

Nothing is retried quietly: a job the agent couldn't start, or that was
running when the agent stopped, is reported FAILED.
"""

from __future__ import annotations

import base64
import io
import json
import os
import tarfile
import tempfile
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath

from roborobo import artifacts, config
from roborobo.cluster import (Report, collecting, finish, jobs_dir, load_jobs, mirror_dir, now,
                              save, stamp, PullHost, host)
from roborobo.config import Program
from roborobo.gitutil import git

ACTIVE = {"QUEUED", "RUNNING"}
ENDED = {"COMPLETED", "FAILED", "TIMEOUT", "CANCELLED"}
# The agent polls every 30 seconds by default; after this it is away (the Mac
# asleep, or the agent not running), and the dashboard says so.
AWAY_AFTER = timedelta(minutes=3)
FETCH_WAIT_SECONDS = 180


# --- submit and cancel ---------------------------------------------------------

def queue(program: Program, h: PullHost, experiment: str, reg: dict, command: list[str],
          code, trees, sent: list[dict], time_limit: str | None, mem: str | None,
          cpus: int | None) -> dict:
    """Queue a checked job for the host's agent."""
    if mem:
        raise SystemExit(f"--mem: {h.name} doesn't limit a job's memory; leave it out")
    sources = [{"name": item["name"], "artifact_id": item["artifact"]["artifact_id"],
                "sub": item["sub"], "host": item["artifact"]["host"],
                "path": artifacts.located(item["artifact"], program, item["sub"])}
               for item in sent]
    jobs_dir(program).mkdir(parents=True, exist_ok=True)
    with collecting(program):
        taken = [int(j["job_id"]) for j in load_jobs(program) if j["host"] == h.name]
        job_id = str(max(taken, default=0) + 1)
        submitted = now()
        run_dir = (f"{h.workdir}/{program.name}/{experiment}/"
                   f"{submitted:%Y%m%dT%H%M%SZ}-{job_id}")
        job = {"host": h.name, "job_id": job_id, "experiment_id": experiment,
               "line_id": reg.get("line_id"), "commit": code.commit,
               "trees": {t.name: t.record() for t in trees},
               "inputs": [item["record"] for item in sent], "input_sources": sources,
               "command": command,
               "limits": {"time": time_limit or h.time, "cpus": cpus or h.cpus},
               "run_dir": run_dir, "submitted_at": stamp(submitted), "state": "QUEUED"}
        save(program, job)
    return job


def cancel(program: Program, job: dict, reason: str) -> dict:
    """A queued job is cancelled at once; a running one when the agent next
    polls, which stops it and reports it CANCELLED."""
    with collecting(program):
        job = json.loads(job_path(program, job).read_text())
        job["cancel_requested"] = {"at": stamp(now()), "reason": reason}
        if job["state"] == "QUEUED":
            job["state"] = "CANCELLED"
        save(program, job)
    return job


def job_path(program: Program, job: dict) -> Path:
    return jobs_dir(program) / f"{job['host']}-{job['job_id']}.json"


def manifest_path(program: Program, job: dict) -> Path:
    return jobs_dir(program) / f"{job['host']}-{job['job_id']}.manifest.tsv"


def manifest(program: Program, job: dict) -> str | None:
    """The manifest the agent made of the job's run folder, or None if the
    job never started."""
    path = manifest_path(program, job)
    return path.read_text() if path.exists() else None


# --- the agent being away ---------------------------------------------------------

def seen_path(program: Program, host_name: str) -> Path:
    return jobs_dir(program) / f".agent-{host_name}"


def last_seen(program: Program, host_name: str) -> datetime | None:
    path = seen_path(program, host_name)
    if not path.exists():
        return None
    return datetime.fromisoformat(json.loads(path.read_text())["seen"].replace("Z", "+00:00"))


def away_note(program: Program, host_name: str, jobs: list[dict]) -> str | None:
    """What to say about jobs waiting on an agent that isn't polling."""
    seen = last_seen(program, host_name)
    if seen is not None and now() - seen <= AWAY_AFTER:
        return None
    queued = sum(1 for j in jobs if j.get("state") == "QUEUED")
    running = sum(1 for j in jobs if j.get("state") == "RUNNING")
    what = ", ".join(part for part in (f"{queued} queued" if queued else "",
                                       f"{running} running" if running else "") if part)
    when = (f"last heard from {ago(now() - seen)} ago" if seen else "never heard from")
    return (f"waiting on {host_name}: its agent was {when} (asleep, or `roborobo agent` isn't "
            f"running); {what or 'its jobs'} wait until it is back")


def away_notes(program: Program, open_jobs: list[dict]) -> list[str]:
    """For the dashboard: a note per pull host whose agent is away while it has jobs."""
    notes = []
    for name in sorted({j["host"] for j in open_jobs}):
        spec = program.hosts.get(name, {})
        if spec.get("kind") == "pull":
            note = away_note(program, name, [j for j in open_jobs if j["host"] == name])
            if note:
                notes.append(note)
    return notes


def ago(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    if minutes < 60:
        return f"{minutes} min"
    if minutes < 48 * 60:
        return f"{minutes // 60} h {minutes % 60} min"
    return f"{minutes // (24 * 60)} days"


# --- program jobs -------------------------------------------------------------------

def collect(program: Program, h: PullHost, mine: list[dict], report: Report) -> None:
    """Record the host's jobs the agent reported ended (called with the
    collection lock held)."""
    for job in mine:
        job["mirror"] = str(mirror_dir(program, job))
        if job.get("mirror_problem"):
            report.problems.append(job["mirror_problem"])
        if job["state"] in ACTIVE:
            report.active.append(job)
            continue
        job["ended_at"] = stamp(now())
        finish(program, h, job, report)
    active = [j for j in mine if j["state"] in ACTIVE]
    note = away_note(program, h.name, active) if active else None
    if note:
        report.waiting.append(note)


# --- the service's side of the agent's requests ----------------------------------------

def served(repos: list[Path], host_name: str) -> dict[str, Program]:
    """The programs served here that have ``host_name`` as a pull host."""
    found = {}
    for repo in repos:
        program = config.load(repo)
        if program.hosts.get(host_name, {}).get("kind") == "pull":
            found[program.name] = program
    return found


def settings(h: PullHost) -> dict:
    return {"workdir": h.workdir, "env": h.env, "fetch": h.fetch,
            "fetch_max_mb": h.fetch_max_mb}


def poll(repos: list[Path], host_name: str, body: dict) -> dict:
    """The agent asks for work. It says which jobs it is running; it is handed
    the queued jobs (now RUNNING), the jobs it is said to run but doesn't (to
    settle and report), cancellations, and fetch requests."""
    running = {(p, str(j)) for p, j in body.get("running", [])}
    out = {"jobs": [], "orphans": [], "cancel": [], "fetches": []}
    for name, program in served(repos, host_name).items():
        h = host(program, host_name)
        jobs_dir(program).mkdir(parents=True, exist_ok=True)
        with collecting(program):
            seen_path(program, host_name).write_text(json.dumps({"seen": stamp(now())}))
            for job in load_jobs(program):
                if job["host"] != host_name or job.get("ended_at"):
                    continue
                key = (name, job["job_id"])
                if job["state"] == "RUNNING" and key not in running:
                    out["orphans"].append({"program": name, "job": job})
                elif job["state"] == "RUNNING" and job.get("cancel_requested"):
                    out["cancel"].append([name, job["job_id"]])
                elif job["state"] == "QUEUED":
                    job["state"] = "RUNNING"
                    job["started_at"] = stamp(now())
                    save(program, job)
                    out["jobs"].append({"program": name, "job": job, "host": settings(h)})
        for request in fetch_requests(program):
            if request["host"] == host_name and request["state"] == "asked":
                out["fetches"].append({"program": name, **request})
    return out


def owned(repos: list[Path], host_name: str, program_name: str, job_id: str
          ) -> tuple[Program, PullHost, dict]:
    program = served(repos, host_name).get(program_name)
    if program is None:
        raise LookupError(f"{program_name} has no pull host {host_name} here")
    path = jobs_dir(program) / f"{host_name}-{job_id}.json"
    if not path.exists():
        raise LookupError(f"{program_name} has no job {host_name}-{job_id}")
    return program, host(program, host_name), json.loads(path.read_text())


def safe_rel(rel: str) -> str:
    path = PurePosixPath(rel)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"{rel!r} is not a path inside the job's folder")
    return path.as_posix()


def report(repos: list[Path], host_name: str, body: dict) -> dict:
    """The agent reports a job: RUNNING with its small files so far, or how it
    ended, with the manifest of its run folder. Says whether it should stop."""
    program, h, _ = owned(repos, host_name, body["program"], str(body["job_id"]))
    state = body["state"]
    if state not in ACTIVE | ENDED or state == "QUEUED":
        raise ValueError(f"{state!r} isn't a state the agent reports")
    with collecting(program):
        job = json.loads((jobs_dir(program) / f"{host_name}-{body['job_id']}.json").read_text())
        if job["state"] != "RUNNING" or job.get("ended_at"):
            raise LookupError(f"job {host_name}-{job['job_id']} is {job['state']}, not running")
        dest = mirror_dir(program, job)
        files = {safe_rel(rel): base64.b64decode(data)
                 for rel, data in body.get("files", {}).items()}
        for rel, data in files.items():
            (dest / "out" / rel).parent.mkdir(parents=True, exist_ok=True)
            (dest / "out" / rel).write_bytes(data)
        if body.get("log") is not None:
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "job.log").write_bytes(base64.b64decode(body["log"]))
        if body.get("mirror_problem"):
            job["mirror_problem"] = body["mirror_problem"]
        for key in ("elapsed", "cpu_hours", "exit_code", "note"):
            if body.get(key) is not None:
                job[key] = body[key]
        job["synced_at"] = stamp(now())
        if state in ENDED:
            if body.get("manifest") is not None:
                manifest_path(program, job).write_text(body["manifest"])
            job["state"] = state
            job["finished_at"] = stamp(now())
        save(program, job)
        return {"cancel": bool(job.get("cancel_requested")) and state == "RUNNING"}


def bundle(repos: list[Path], host_name: str, program_name: str, job_id: str,
           tree: str) -> tuple[bytes, str]:
    """A git bundle holding one tree's commit, and the ref it is under."""
    _, _, job = owned(repos, host_name, program_name, job_id)
    record = job["trees"].get(tree)
    if record is None:
        raise LookupError(f"job {host_name}-{job_id} has no tree {tree!r}")
    repo, commit = Path(record["repo"]), record["commit"]
    ref = f"refs/roborobo-bundle/{uuid.uuid4().hex}"
    git(repo, "update-ref", ref, commit)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tree.bundle"
            git(repo, "bundle", "create", "-q", str(path), ref)
            return path.read_bytes(), ref
    finally:
        git(repo, "update-ref", "-d", ref)


def input_tar(repos: list[Path], host_name: str, program_name: str, job_id: str,
              index: int) -> bytes:
    """An input the service holds, as a gzipped tar named as it lands in in/."""
    _, _, job = owned(repos, host_name, program_name, job_id)
    source = job["input_sources"][index]
    if source["host"] != artifacts.here():
        raise LookupError(f"input {source['name']} is on {source['host']}, not with the service")
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        tar.add(source["path"], arcname=source["name"])
    return buffer.getvalue()


# --- program fetch -----------------------------------------------------------------

def fetch_dir(program: Program) -> Path:
    return jobs_dir(program) / "fetch"


def fetch_requests(program: Program) -> list[dict]:
    folder = fetch_dir(program)
    if not folder.exists():
        return []
    return [json.loads(p.read_text()) for p in sorted(folder.glob("*.json"))]


def fetch(program: Program, h: PullHost, artifact: dict, sub: str, limit: int) -> Path:
    """Ask the agent for an artifact (or part of it) and wait for it to land
    in tmp/fetch/. Fails if the agent doesn't send it in time."""
    request_id = uuid.uuid4().hex[:12]
    dest = artifacts.data_dir(program) / "tmp" / "fetch" / artifact["artifact_id"] / sub
    request = {"id": request_id, "host": h.name, "artifact_id": artifact["artifact_id"],
               "path": artifacts.located(artifact, program, sub), "max_mb": limit,
               "dest": str(dest), "asked_at": stamp(now()), "state": "asked"}
    path = fetch_dir(program) / f"{request_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(request))
    try:
        deadline = time.monotonic() + FETCH_WAIT_SECONDS
        while time.monotonic() < deadline:
            current = json.loads(path.read_text())
            if current["state"] == "delivered":
                return dest
            if current["state"] == "failed":
                raise SystemExit(f"{h.name} couldn't send {request['path']}: {current['error']}")
            time.sleep(1)
        seen = last_seen(program, h.name)
        when = f"last heard from {ago(now() - seen)} ago" if seen else "never heard from"
        raise SystemExit(f"{h.name} didn't send {request['path']} within "
                         f"{FETCH_WAIT_SECONDS} s; its agent was {when}. Nothing was fetched")
    finally:
        path.unlink(missing_ok=True)


def deliver(repos: list[Path], host_name: str, program_name: str, request_id: str,
            data: bytes | None, error: str | None) -> None:
    """The agent answers a fetch request: a gzipped tar of the part asked
    for, or why it couldn't."""
    program = served(repos, host_name).get(program_name)
    if program is None:
        raise LookupError(f"{program_name} has no pull host {host_name} here")
    path = fetch_dir(program) / f"{request_id}.json"
    if not path.exists():
        raise LookupError(f"no fetch request {request_id} is waiting (it may have timed out)")
    request = json.loads(path.read_text())
    if request["host"] != host_name:
        raise LookupError(f"fetch request {request_id} is for {request['host']}")
    if error is None:
        dest = Path(request["dest"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            names = tar.getnames()
            top = {PurePosixPath(n).parts[0] for n in names}
            if top != {dest.name}:
                raise ValueError(f"the tar holds {sorted(top)}, not {dest.name}")
            tar.extractall(dest.parent, filter="data")
        request["state"] = "delivered"
    else:
        request.update(state="failed", error=error)
    path.write_text(json.dumps(request))


def token_for(host_name: str) -> str | None:
    """The agent token of a pull host: ``ROBOROBO_AGENT_TOKEN_<HOST>`` in the
    service's environment (a Kubernetes secret)."""
    key = "ROBOROBO_AGENT_TOKEN_" + "".join(c if c.isalnum() else "_" for c in host_name).upper()
    return os.environ.get(key) or None
