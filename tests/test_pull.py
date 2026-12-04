"""Jobs on a pull host (the Mac), end to end.

The service's API runs here on a real port, ``roborobo agent`` runs as a
real subprocess polling it, and jobs run as real processes in a stand-in
Mac folder. Nothing is faked.
"""

import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from roborobo import artifacts, cli, cluster, config, pull, service_api

TOKEN = "agent-secret"
REGISTRATION = {"record": "registration", "experiment_id": "E0001",
                "at": "2026-11-19T12:00:00Z", "by": "agent", "rq_id": "RQ1",
                "line_id": "L0001", "hypothesis": "h", "host": "mac",
                "method": "on the Mac, where the C build behaves", "judged_by": "j",
                "falsified_if": "f", "cost_estimate": {"compute_hours": 1}}


def run(*argv):
    with pytest.raises(SystemExit) as done:
        cli.main([str(a) for a in argv])
    return done.value.code


def refused(*argv):
    """The message a command stopped with."""
    code = run(*argv)
    assert isinstance(code, str), f"expected a refusal, got exit {code}"
    return code


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True).stdout


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch, tmp_path, signing_key):
    from conftest import isolated_gitconfig
    isolated_gitconfig(monkeypatch, tmp_path, signing_key)


@pytest.fixture
def program(tmp_path):
    tools = tmp_path / "tools"
    tools.mkdir()
    git(tools, "init", "-q")
    (tools / "hello.txt").write_text("hello from tools\n")
    git(tools, "add", "-A")
    git(tools, "commit", "-q", "-m", "tools")
    repo = tmp_path / "demo"
    assert run("new", repo, "--name", "demo", "--title", "A demonstration program",
               "--scientist", "Pat", "--data-dir", str(tmp_path / "demo-data")) == 0
    with (repo / "program.toml").open("a") as toml:
        toml.write(f'\n[hosts.mac]\nkind = "pull"\nworkdir = "{tmp_path / "mac"}"\nslots = 2\n'
                   f'env = {{GREETING = "hi"}}\n'
                   f'\n[hosts.hatteras]\nkind = "slurm"\nssh = "ht1"\n'
                   f'workdir = "{tmp_path / "cluster"}"\nslots = 2\n')
    (repo / "pyproject.toml").write_text('[project]\nname = "demo"\nversion = "0"\n'
                                         'dependencies = ["tools"]\n\n[tool.uv.sources]\n'
                                         'tools = { path = "../tools", editable = true }\n')
    (repo / "ledger" / "experiments.jsonl").write_text(json.dumps(REGISTRATION) + "\n")
    (repo / "sim.sh").write_text(
        'echo "seed $1" > "$ROBOROBO_OUT/result.txt"\n'
        'echo big > "$ROBOROBO_OUT/checkpoint-0001.npz"\n'
        'echo "greeting $GREETING threads $OMP_NUM_THREADS job $ROBOROBO_JOB"\n'
        'cat ../tools/hello.txt\n'
        'if [ -d "$ROBOROBO_IN" ]; then ls "$ROBOROBO_IN"; fi\n'
        'echo "token ${ROBOROBO_AGENT_TOKEN:-none}"\n'
        'echo "code at $(git rev-parse HEAD) on $(git branch --show-current)"\n'
        'exit "${2:-0}"\n')
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "register E0001")
    return repo


@pytest.fixture
def api(program, monkeypatch):
    """The service's API, serving the program, with the Mac's agent token."""
    monkeypatch.setenv("ROBOROBO_AGENT_TOKEN_MAC", TOKEN)
    server = service_api.serve("127.0.0.1", 0, service_api.RunTokens(), repos=[program])
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def agent(api, *extra, token=TOKEN):
    env = {**os.environ, "ROBOROBO_AGENT_TOKEN": token}
    env.pop("ROBOROBO_AGENT_TOKEN_MAC", None)
    return subprocess.Popen([sys.executable, "-m", "roborobo.agent", "agent", "--host", "mac",
                             "--service", api, "--poll-seconds", "0.2", *extra],
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def agent_once(api, **kwargs):
    proc = agent(api, "--once", **kwargs)
    out, _ = proc.communicate(timeout=120)
    return proc.returncode, out


def submit(program, *command, extra=()):
    return run("submit", "--repo", program, "--host", "mac", "--experiment", "E0001", *extra,
               "--", *command)


def job_file(program, job_id="1"):
    folder = Path(config.load(program).data_dir) / "jobs"
    return json.loads((folder / f"mac-{job_id}.json").read_text())


def wait_for(predicate, what, seconds=60):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.1)
    raise AssertionError(f"timed out waiting for {what}")


def test_pull_host_job_end_to_end(program, api, capsys, tmp_path):
    assert submit(program, "bash", "sim.sh", "7") == 0
    assert "on mac" in capsys.readouterr().out
    job = job_file(program)
    assert job["state"] == "QUEUED" and job["limits"] == {"time": "1:00:00", "cpus": 1}
    assert set(job["trees"]) == {"code", "tools"}
    assert job["run_dir"].startswith(str(tmp_path / "mac" / "demo" / "E0001"))

    # No agent yet: the job waits, and program jobs says so without failing.
    assert run("jobs", "--repo", program) == 0
    out = capsys.readouterr().out
    assert "QUEUED" in out and "waiting on mac" in out and "never heard from" in out

    code, log = agent_once(api)
    assert code == 0, log
    assert "ended COMPLETED" in log

    assert run("jobs", "--repo", program) == 0
    out = capsys.readouterr().out
    assert "ended   mac 1 E0001 COMPLETED" in out and "-> A0001" in out
    assert "waiting" not in out

    job = job_file(program)
    run_dir = Path(job["run_dir"])
    assert (run_dir / "out" / "result.txt").read_text() == "seed 7\n"
    log_text = (run_dir / "job.log").read_text()
    commit = git(program, "rev-parse", "HEAD").strip()
    assert "greeting hi threads 1 job mac-1" in log_text
    assert "hello from tools" in log_text
    assert "token none" in log_text  # the agent's token isn't passed to jobs
    assert f"code at {commit} on main" in log_text
    assert job["cpu_hours"] >= 0 and job["exit_code"] == "0:0"

    # The record, as for a Slurm job.
    record = json.loads((program / job["record"]).read_text())
    assert record["state"] == "COMPLETED" and record["trees"]["code"]["commit"] == commit
    artifact = json.loads((program / "ledger" / "artifacts.jsonl").read_text().splitlines()[0])
    assert artifact["host"] == "mac" and artifact["path"] == str(run_dir)
    assert artifact["job"] == {"host": "mac", "job_id": "1", "state": "COMPLETED"}
    manifest = (program / artifact["manifest"]).read_text()
    assert "out/result.txt" in manifest and "job.log" in manifest
    assert "out/checkpoint-0001.npz" in manifest  # recorded, though not mirrored

    # Only the small files come to the service's side.
    mirror = Path(job["mirror"])
    assert (mirror / "out" / "result.txt").read_text() == "seed 7\n"
    assert not (mirror / "out" / "checkpoint-0001.npz").exists()
    assert "hello from tools" in (mirror / "job.log").read_text()

    # Data on the Mac is checked on the Mac, not here.
    prog = config.load(program)
    problems, notes = artifacts.check(prog, artifacts.load(prog))
    assert not [text for text in problems + notes if "A0001" in text]


def test_failed_job_is_reported(program, api, capsys):
    assert submit(program, "bash", "sim.sh", "7", "3") == 0
    code, log = agent_once(api)
    assert code == 0, log
    assert run("jobs", "--repo", program) == 1
    out = capsys.readouterr().out
    assert "FAILED" in out and "exit 3:0" in out and "problem" in out


def test_job_that_cant_be_set_up_fails_and_isnt_retried(program, api, capsys):
    assert submit(program, "bash", "sim.sh", "7") == 0
    Path(job_file(program)["run_dir"]).mkdir(parents=True)  # in the way
    code, log = agent_once(api)
    assert code == 0, log
    assert "already exists" in log
    assert job_file(program)["state"] == "FAILED"
    assert run("jobs", "--repo", program) == 1
    assert "FAILED" in capsys.readouterr().out
    code, log = agent_once(api)  # nothing queued again
    assert code == 0 and "ended" not in log


def test_submit_checks(program):
    base = ("submit", "--repo", program, "--experiment", "E0001")
    assert "doesn't limit a job's memory" in refused(*base, "--host", "mac", "--mem", "8G",
                                                      "--", "true")
    assert "registered to run on mac" in refused(*base, "--host", "hatteras", "--", "true")
    assert "no registration" in refused("submit", "--repo", program, "--host", "mac",
                                        "--experiment", "E0009", "--", "true")
    (program / "sim.sh").write_text("dirty\n")
    assert "uncommitted changes" in refused(*base, "--host", "mac", "--", "bash", "sim.sh")
    git(program, "checkout", "sim.sh")
    assert submit(program, "true") == 0
    assert submit(program, "true") == 0
    assert "all 2 slots in use" in refused(*base, "--host", "mac", "--", "true")


def test_a_registration_must_name_its_host(program):
    """Without a host, a registration once let a job go anywhere."""
    loose = {k: v for k, v in REGISTRATION.items() if k != "host"} | {"experiment_id": "E0002"}
    with (program / "ledger" / "experiments.jsonl").open("a") as ledger:
        ledger.write(json.dumps(loose) + "\n")
    git(program, "commit", "-qam", "register E0002 with no host")
    for name in ("mac", "hatteras"):
        message = refused("submit", "--repo", program, "--host", name, "--experiment", "E0002",
                          "--", "true")
        assert "doesn't say where it runs" in message and f'"host": "{name}"' in message
    assert not (Path(config.load(program).data_dir) / "jobs").exists()


def test_unknown_kind_is_refused(program, capsys):
    toml = (program / "program.toml").read_text().replace('kind = "pull"', 'kind = "ftp"')
    (program / "program.toml").write_text(toml)
    git(program, "commit", "-qam", "ftp")
    assert "kind must be one of slurm, pull" in refused(
        "submit", "--repo", program, "--host", "mac", "--experiment", "E0001", "--", "true")


def test_cancel_queued_job(program, api, capsys):
    assert submit(program, "bash", "sim.sh") == 0
    assert run("cancel", "--repo", program, "mac-1", "--reason", "wrong seed") == 0
    assert run("jobs", "--repo", program) == 0
    out = capsys.readouterr().out
    assert "CANCELLED" in out and "no artifact (it never started)" in out
    assert not (program / "ledger" / "artifacts.jsonl").read_text().strip()
    code, log = agent_once(api)
    assert code == 0 and "E0001" not in log  # nothing for the agent


def test_cancel_running_job(program, api, capsys):
    assert submit(program, "sleep", "60") == 0
    proc = agent(api)
    try:
        wait_for(lambda: Path(job_file(program).get("run_dir")).joinpath("job.log").exists()
                 and job_file(program)["state"] == "RUNNING", "the job to start")
        assert run("cancel", "--repo", program, "1", "--reason", "taking too long") == 0
        wait_for(lambda: job_file(program)["state"] == "CANCELLED", "the agent to cancel it")
    finally:
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=60)
    assert "ended CANCELLED" in out
    assert run("jobs", "--repo", program) == 0  # cancelled on request: not a problem
    assert "CANCELLED" in capsys.readouterr().out and job_file(program)["artifact_id"] == "A0001"


def test_stopping_the_agent_fails_its_jobs(program, api, capsys):
    assert submit(program, "sleep", "60") == 0
    proc = agent(api)
    wait_for(lambda: job_file(program)["state"] == "RUNNING"
             and Path(job_file(program)["run_dir"], "job.log").exists(), "the job to start")
    proc.send_signal(signal.SIGTERM)
    out, _ = proc.communicate(timeout=60)
    assert "stopping; 1 job(s) running" in out
    job = job_file(program)
    assert job["state"] == "FAILED" and "agent was stopped" in job["note"]
    assert run("jobs", "--repo", program) == 1


def test_a_job_left_running_by_a_killed_agent_is_failed(program, api, capsys):
    assert submit(program, "sleep", "2") == 0
    proc = agent(api)
    wait_for(lambda: job_file(program)["state"] == "RUNNING"
             and Path(job_file(program)["run_dir"], "job.log").exists(), "the job to start")
    proc.kill()  # no chance to report
    proc.communicate(timeout=30)
    assert job_file(program)["state"] == "RUNNING"
    code, log = agent_once(api)
    assert code == 0, log
    job = job_file(program)
    assert job["state"] == "FAILED" and "stopped or restarted" in job["note"]
    assert run("jobs", "--repo", program) == 1
    assert "A0001" in capsys.readouterr().out  # its folder is still recorded


def test_time_limit(program, api, capsys):
    assert submit(program, "sleep", "60", extra=["--time", "0:01"]) == 0
    code, log = agent_once(api)
    assert code == 0, log
    assert job_file(program)["state"] == "TIMEOUT"
    assert run("jobs", "--repo", program) == 1


def test_inputs_from_the_service_and_from_the_mac(program, api, capsys):
    data = Path(config.load(program).data_dir)
    (data / "runs" / "E0001" / "seed").mkdir(parents=True)
    (data / "runs" / "E0001" / "seed" / "x.txt").write_text("from the service\n")
    assert run("record", "--repo", program, "runs/E0001") == 0
    git(program, "add", "-A")
    git(program, "commit", "-qm", "record A0001")
    assert submit(program, "bash", "sim.sh", "1", extra=["--input", "A0001:seed"]) == 0
    assert agent_once(api)[0] == 0
    assert run("jobs", "--repo", program) == 0  # its run folder becomes A0002
    first = job_file(program)
    assert (Path(first["run_dir"]) / "in" / "seed" / "x.txt").read_text() == "from the service\n"
    git(program, "add", "-A")
    git(program, "commit", "-qm", "record job 1")

    # An earlier Mac job's output is copied on the Mac.
    assert submit(program, "bash", "sim.sh", "2", extra=["--input", "A0002:out"]) == 0
    code, log = agent_once(api)
    assert code == 0, log
    second = job_file(program, "2")
    assert (Path(second["run_dir"]) / "in" / "out" / "result.txt").read_text() == "seed 1\n"
    capsys.readouterr()


def test_fetch_asks_the_agent(program, api, capsys):
    assert submit(program, "bash", "sim.sh", "5") == 0
    assert agent_once(api)[0] == 0
    assert run("jobs", "--repo", program) == 0
    capsys.readouterr()
    proc = agent(api)
    try:
        assert run("fetch", "--repo", program, "A0001:out/result.txt") == 0
        where = Path(capsys.readouterr().out.strip())
        assert where.read_text() == "seed 5\n"
        assert "doesn't exist on mac" in refused("fetch", "--repo", program,
                                                 "A0001:out/missing.txt")
    finally:
        proc.send_signal(signal.SIGTERM)
        proc.communicate(timeout=60)


def test_fetch_fails_when_the_agent_is_away(program, api, capsys, monkeypatch):
    assert submit(program, "bash", "sim.sh", "5") == 0
    assert agent_once(api)[0] == 0
    assert run("jobs", "--repo", program) == 0
    monkeypatch.setattr(pull, "FETCH_WAIT_SECONDS", 1)
    assert "never heard from" not in (message := refused("fetch", "--repo", program, "A0001"))
    assert "didn't send" in message and "last heard from 0 min ago" in message


def test_agent_token_is_checked(program, api):
    code, log = agent_once(api, token="wrong")
    assert code != 0 and "403" in log
    req = urllib.request.Request(api + "/agent/poll", data=b"{}", method="POST",
                                 headers={"X-Roborobo-Host": "mac"})
    with pytest.raises(urllib.error.HTTPError) as refused:
        urllib.request.urlopen(req)
    assert refused.value.code == 403
    # A run's token doesn't open the agent's endpoints, nor the agent's the run's.
    req = urllib.request.Request(api + "/program", method="POST", data=json.dumps(
        {"argv": ["jobs"], "repo": str(program), "token": TOKEN}).encode())
    with pytest.raises(urllib.error.HTTPError) as refused:
        urllib.request.urlopen(req)
    assert refused.value.code == 403


def test_dashboard_says_jobs_wait_for_the_agent(program, api):
    assert submit(program, "sleep", "1") == 0
    prog = config.load(program)
    open_jobs = [j for j in cluster.load_jobs(prog) if not j.get("ended_at")]
    notes = pull.away_notes(prog, open_jobs)
    assert notes and "1 queued wait until it is back" in notes[0]
    assert agent_once(api)[0] == 0
    assert pull.away_notes(prog, [j for j in cluster.load_jobs(prog)
                                  if not j.get("ended_at")]) == []
