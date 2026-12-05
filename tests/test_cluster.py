"""program submit and program jobs, end to end against a stand-in cluster.

``ssh``, ``sbatch`` and ``sacct`` on PATH are small scripts: ssh runs its
command here (so git push and clone, rsync and the size check really run),
sbatch runs the job script at once and records how it ended, and sacct
reports that. Everything but Slurm itself is real.
"""

import json
import os
import fcntl
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from roborobo import cli, cluster, config

FAKE_SSH = """\
import subprocess, sys
args = sys.argv[1:]
while args[0].startswith("-"):
    args = args[2:] if args[0] == "-o" else args[1:]
sys.exit(subprocess.run(["bash", "-c", " ".join(args[1:])]).returncode)
"""

FAKE_SBATCH = """\
import os, pathlib, re, subprocess, sys
state = pathlib.Path(os.environ["FAKE_SLURM"])
script = pathlib.Path(sys.argv[-1])
counter = state / "next"
job_id = int(counter.read_text()) if counter.exists() else 1001
counter.write_text(str(job_id + 1))
if (state / "hold").exists():
    (state / str(job_id)).write_text("PENDING")
elif (state / "running").exists():
    log = re.search(r"#SBATCH --output=(\\S+)", script.read_text())[1].replace("%j", str(job_id))
    with open(log, "w") as out:
        subprocess.run(["bash", str(script)], stdout=out, stderr=subprocess.STDOUT)
    (state / str(job_id)).write_text("RUNNING")
else:
    log = re.search(r"#SBATCH --output=(\\S+)", script.read_text())[1].replace("%j", str(job_id))
    with open(log, "w") as out:
        code = subprocess.run(["bash", str(script)], stdout=out, stderr=subprocess.STDOUT).returncode
    (state / str(job_id)).write_text("COMPLETED" if code == 0 else f"FAILED {code}")
print(f"{job_id};hatteras")
"""

FAKE_SACCT = """\
import os, pathlib, sys
state = pathlib.Path(os.environ["FAKE_SLURM"])
ids = sys.argv[sys.argv.index("-j") + 1].split(",")
for job_id in ids:
    path = state / job_id
    if path.exists():
        status, *code = path.read_text().split()
        print(f"{job_id}|{status}|{code[0] if code else 0}:0|00:00:02|7200|c0101")
"""


def run(*argv):
    with pytest.raises(SystemExit) as done:
        cli.main([str(a) for a in argv])
    return done.value.code


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True).stdout


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch, tmp_path, signing_key):
    """No global git config but a fixed identity that signs approvals."""
    from conftest import isolated_gitconfig
    isolated_gitconfig(monkeypatch, tmp_path, signing_key)


@pytest.fixture
def slurm(monkeypatch, tmp_path):
    """A stand-in cluster; returns its state folder."""
    bin_dir, state = tmp_path / "bin", tmp_path / "slurm"
    bin_dir.mkdir()
    state.mkdir()
    for name, source in (("ssh", FAKE_SSH), ("sbatch", FAKE_SBATCH), ("sacct", FAKE_SACCT)):
        path = bin_dir / name
        path.write_text(f"#!{sys.executable}\n{source}")
        path.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_SLURM", str(state))
    return state


REGISTRATION = {"record": "registration", "experiment_id": "E0001", "host": "hatteras",
                "at": "2026-11-19T12:00:00Z", "by": "agent", "rq_id": "RQ1",
                "line_id": "L0001", "hypothesis": "h", "method": "on hatteras, because long",
                "judged_by": "j", "falsified_if": "f", "cost_estimate": {"compute_hours": 1}}


@pytest.fixture
def tools(tmp_path):
    """A sibling repository the program uses as a uv path source, as sequel
    uses research-programs."""
    repo = tmp_path / "tools"
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "hello.txt").write_text("hello from tools\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "tools")
    return repo


@pytest.fixture
def program(tmp_path, slurm, tools):
    repo = tmp_path / "demo"
    assert run("new", repo, "--name", "demo", "--title", "A demonstration program",
               "--scientist", "Pat", "--data-dir", str(tmp_path / "demo-data")) == 0
    with (repo / "program.toml").open("a") as toml:
        toml.write(f'\n[hosts.hatteras]\nkind = "slurm"\nssh = "ht1"\n'
                   f'workdir = "{tmp_path / "cluster"}"\nslots = 2\nmem = "1G"\n'
                   f'env = {{UV_LINK_MODE = "copy"}}\n')
    (repo / "pyproject.toml").write_text('[project]\nname = "demo"\nversion = "0"\n'
                                         'dependencies = ["tools"]\n\n[tool.uv.sources]\n'
                                         'tools = { path = "../tools", editable = true }\n')
    (repo / "ledger" / "experiments.jsonl").write_text(json.dumps(REGISTRATION) + "\n")
    (repo / "sim.sh").write_text('echo "seed $1" > "$ROBOROBO_OUT/result.txt"\n'
                                 'echo big > "$ROBOROBO_OUT/checkpoint-0001.npz"\n'
                                 'echo "uv mode $UV_LINK_MODE"\n'
                                 'cat ../tools/hello.txt\n'
                                 'echo "code at $(git rev-parse HEAD) on $(git branch --show-current)"\n')
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "register E0001")
    return repo


def test_new_program_documents_hosts(program):
    toml = (program / "program.toml").read_text()
    assert "# [hosts.hatteras]" in toml and "\n# env = {" in toml and "\n# fetch = [" in toml


def test_submit_then_collect(program, slurm, capsys):
    assert run("submit", "--repo", program, "--host", "hatteras", "--experiment", "E0001",
               "--", "bash", "sim.sh", "7") == 0
    assert "submitted E0001 as job 1001 on hatteras" in capsys.readouterr().out
    job = cluster.load_jobs(config.load(program))[0]
    assert job["commit"] == git(program, "rev-parse", "HEAD").strip()
    assert job["line_id"] == "L0001" and job["sbatch"]["mem"] == "1G"
    assert job["trees"]["tools"]["commit"] == \
        git(program.parent / "tools", "rev-parse", "HEAD").strip()
    script = (Path(job["run_dir"]) / "job.sh").read_text()
    assert "#SBATCH --job-name=demo-E0001" in script and "#SBATCH --mem=1G" in script
    assert "export UV_LINK_MODE=copy" in script
    # Nov 29: eleven one-core jobs died on a 48-core node, OpenBLAS unable to
    # allocate for threads the job had no cores for.
    assert "export OPENBLAS_NUM_THREADS=1" in script and "export OMP_NUM_THREADS=1" in script

    assert run("jobs", "--repo", program) == 0
    out = capsys.readouterr().out
    assert "ended   hatteras 1001 E0001 COMPLETED" in out and "2.0 CPU-h" in out
    mirror = program.parent / "demo-data" / "mirror" / "E0001" / "hatteras-1001"
    assert (mirror / "out" / "result.txt").read_text() == "seed 7\n"
    assert not (mirror / "out" / "checkpoint-0001.npz").exists()  # not a small file
    assert not (program.parent / "demo-data" / "runs").exists()  # outputs stay on the cluster
    log = (mirror / "slurm-1001.out").read_text()
    assert "uv mode copy" in log and "hello from tools" in log
    assert f"code at {job['commit']} on main" in log  # a real checkout, on its branch
    recorded = json.loads((program / "evidence" / "E0001" / "hatteras-1001.json").read_text())
    assert recorded["state"] == "COMPLETED" and recorded["cpu_hours"] == 2.0
    assert recorded["artifact_id"] == "A0001" and "-> A0001" in out

    artifact = json.loads((program / "ledger" / "artifacts.jsonl").read_text())
    assert artifact["host"] == "hatteras" and artifact["path"] == job["run_dir"]
    assert artifact["provenance"] == "job" and artifact["line_id"] == "L0001"
    assert artifact["code"]["code"]["commit"] == job["commit"]
    assert artifact["job"] == {"host": "hatteras", "job_id": "1001", "state": "COMPLETED"}
    manifest = (program / artifact["manifest"]).read_text().splitlines()
    assert [row.split("\t")[2] for row in manifest] == [
        "out/checkpoint-0001.npz", "out/result.txt", "slurm-1001.out"]
    assert artifact["files"] == 3

    assert run("jobs", "--repo", program) == 0
    assert "no jobs in flight" in capsys.readouterr().out


def test_a_line_records_only_its_own_jobs(program, capsys):
    """Lines share the job files but not a branch: a job recorded in two
    worktrees gets two artifacts and two job records, which conflict when the
    lines merge (sequel, Nov 29)."""
    with (program / "ledger" / "experiments.jsonl").open("a") as ledger:
        ledger.write(json.dumps(REGISTRATION | {"experiment_id": "E0002",
                                                "line_id": "L0002"}) + "\n")
    git(program, "commit", "-qam", "register E0002")
    for experiment in ("E0001", "E0002"):
        assert run("submit", "--repo", program, "--host", "hatteras", "--experiment",
                   experiment, "--", "bash", "sim.sh", "7") == 0
    line = program.parent / "demo.L0002"
    git(program, "worktree", "add", "-q", "-b", "line/L0002", str(line))
    capsys.readouterr()

    assert run("jobs", "--repo", line) == 0
    out = capsys.readouterr().out
    assert "ended   hatteras 1002 E0002 COMPLETED" in out and "1001" not in out
    assert "1 job(s) of other lines not looked at" in out
    assert (line / "evidence/E0002/hatteras-1002.json").exists()
    assert not (line / "evidence/E0001").exists()
    assert len((line / "ledger/artifacts.jsonl").read_text().splitlines()) == 1

    assert run("jobs", "--repo", program) == 0   # the program's clone records the rest
    out = capsys.readouterr().out
    assert "ended   hatteras 1001 E0001 COMPLETED" in out and "1002" not in out
    assert not (program / "evidence/E0002").exists()
    assert len((program / "ledger/artifacts.jsonl").read_text().splitlines()) == 1

    assert run("jobs", "--repo", line) == 0
    assert capsys.readouterr().out == "no jobs in flight\n"


def test_one_collection_at_a_time(program):
    """A second ``program jobs`` waits for the first, then finds its job
    already recorded."""
    assert run("submit", "--repo", program, "--host", "hatteras", "--experiment", "E0001",
               "--", "bash", "sim.sh", "7") == 0
    prog = config.load(program)
    reports = []
    waiting = threading.Thread(target=lambda: reports.append(cluster.refresh(prog)))
    with (cluster.jobs_dir(prog) / ".lock").open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        waiting.start()
        waiting.join(timeout=1)
        assert waiting.is_alive() and not reports
        first = cluster.collect(prog)   # the collection that holds the lock
    waiting.join(timeout=60)
    assert [job["job_id"] for job in first.ended] == ["1001"]
    assert reports[0].ended == [] and reports[0].active == []
    assert len((program / "ledger" / "artifacts.jsonl").read_text().splitlines()) == 1


def test_failed_job_is_reported_and_its_log_fetched(program, capsys):
    assert run("submit", "--repo", program, "--host", "hatteras", "--experiment", "E0001",
               "--", "bash", "-c", "echo broke; exit 3") == 0
    assert run("jobs", "--repo", program) == 1
    out = capsys.readouterr().out
    assert "ended FAILED (exit 3:0)" in out
    log = program.parent / "demo-data/mirror/E0001/hatteras-1001/slurm-1001.out"
    assert "broke" in log.read_text()


def test_pending_jobs_hold_slots(program, slurm, capsys):
    (slurm / "hold").touch()
    for _ in range(2):
        assert run("submit", "--repo", program, "--host", "hatteras", "--experiment",
                   "E0001", "--", "true") == 0
    assert "all 2 slots in use" in run("submit", "--repo", program, "--host", "hatteras",
                                       "--experiment", "E0001", "--", "true")
    capsys.readouterr()
    assert run("jobs", "--repo", program) == 0
    assert capsys.readouterr().out.count("running hatteras") == 2


def test_vanished_job_is_a_problem(program, slurm, capsys):
    (slurm / "hold").touch()
    run("submit", "--repo", program, "--host", "hatteras", "--experiment", "E0001", "--", "true")
    (slurm / "1001").unlink()
    prog = config.load(program)
    job = cluster.load_jobs(prog)[0]
    job["submitted_at"] = "2026-01-01T00:00:00Z"
    cluster.save(prog, job)
    assert run("jobs", "--repo", program) == 1
    assert "unknown to sacct; it has vanished" in capsys.readouterr().out


def test_big_outputs_stay_on_the_cluster(program, capsys):
    toml = program / "program.toml"
    toml.write_text(toml.read_text().replace('mem = "1G"', 'mem = "1G"\nfetch_max_mb = 1'))
    git(program, "commit", "-q", "-am", "smaller fetch limit")
    run("submit", "--repo", program, "--host", "hatteras", "--experiment", "E0001", "--",
        "bash", "-c", 'head -c 3000000 /dev/zero > "$ROBOROBO_OUT/big.json"')
    assert run("jobs", "--repo", program) == 1
    assert "over fetch_max_mb=1; copied only the log" in capsys.readouterr().out
    assert (program / "evidence/E0001/hatteras-1001.json").exists()
    assert not (program.parent / "demo-data/mirror/E0001/hatteras-1001/out").exists()


def test_unknown_host_is_refused(program):
    assert "host 'ashe' is not in program.toml" in run(
        "submit", "--repo", program, "--host", "ashe", "--experiment", "E0001", "--", "true")


def test_unregistered_experiment_is_refused(program):
    assert "E0002 has no registration" in run(
        "submit", "--repo", program, "--host", "hatteras", "--experiment", "E0002", "--", "true")


def test_experiment_with_outcome_is_refused(program):
    outcome = {"record": "outcome", "experiment_id": "E0001", "at": "2026-11-19T13:00:00Z",
               "by": "agent", "status": "supported", "result": "r", "cost_actual": {},
               "evidence": []}
    with (program / "ledger" / "experiments.jsonl").open("a") as ledger:
        ledger.write(json.dumps(outcome) + "\n")
    git(program, "commit", "-q", "-am", "outcome")
    assert "already has an outcome" in run(
        "submit", "--repo", program, "--host", "hatteras", "--experiment", "E0001", "--", "true")


def test_no_new_jobs_once_a_budget_is_spent(program):
    # Being over budget used to fail program check, which kept the line's
    # recorded work out of main though the money was already gone. Now it
    # stops what would spend more.
    (program / "budgets.yaml").write_text(
        "budgets:\n  cpu_hours:\n    - {max: 1, per: program, where: [local, hatteras]}\n")
    outcome = {"record": "outcome", "experiment_id": "E0001", "at": "2026-11-19T13:00:00Z",
               "by": "agent", "status": "supported", "result": "It ran long.",
               "cost_actual": {"cpu_hours": 3}, "evidence": []}
    with (program / "ledger" / "experiments.jsonl").open("a") as ledger:
        ledger.write(json.dumps(dict(REGISTRATION, experiment_id="E0002")) + "\n")
        ledger.write(json.dumps(dict(outcome, experiment_id="E0002")) + "\n")
    git(program, "commit", "-q", "-am", "spent")
    refused = str(run("submit", "--repo", program, "--host", "hatteras", "--experiment",
                      "E0001", "--", "true"))
    assert "cpu_hours is over budget: 3 of 1 per program" in refused
    assert "No new jobs" in refused


def test_uncommitted_code_is_refused(program):
    (program / "sim.sh").write_text("echo changed\n")
    assert "commit first" in run("submit", "--repo", program, "--host", "hatteras",
                                 "--experiment", "E0001", "--", "bash", "sim.sh")


def test_engine_tree_and_inputs(program, capsys):
    git(program, "branch", "method/nudge")
    git(program, "checkout", "-q", "method/nudge")
    (program / "engine.txt").write_text("nudge engine\n")
    git(program, "add", "-A")
    git(program, "commit", "-q", "-m", "nudge")
    git(program, "checkout", "-q", "main")
    start = program.parent / "demo-data" / "runs" / "E0000" / "start"
    start.mkdir(parents=True)
    (start / "checkpoint.npz").write_text("state\n")
    assert run("record", "--repo", program, start.parent) == 0
    assert run("submit", "--repo", program, "--host", "hatteras", "--experiment", "E0001",
               "--tree", "engine=method/nudge", "--input", start, "--", "bash", "-c",
               'cat ../engine/engine.txt "$ROBOROBO_IN/start/checkpoint.npz"; '
               'git -C ../engine branch --show-current; test ! -e engine.txt') == 0
    job = cluster.load_jobs(config.load(program))[0]
    assert job["trees"]["engine"]["branch"] == "method/nudge"
    assert job["inputs"] == [{"artifact_id": "A0001", "path": "start"}]
    assert run("jobs", "--repo", program) == 0
    log = (program.parent / "demo-data/mirror/E0001/hatteras-1001/slurm-1001.out").read_text()
    assert log.split() == ["nudge", "engine", "state", "method/nudge"]


def test_running_jobs_sync_progress(program, slurm, capsys):
    (slurm / "running").touch()
    run("submit", "--repo", program, "--host", "hatteras", "--experiment", "E0001", "--",
        "bash", "sim.sh", "3")
    capsys.readouterr()
    assert run("jobs", "--repo", program) == 0
    out = capsys.readouterr().out
    assert "running hatteras 1001 E0001 RUNNING" in out
    mirror = program.parent / "demo-data/mirror/E0001/hatteras-1001"
    assert (mirror / "out" / "result.txt").read_text() == "seed 3\n"
    assert not (program / "ledger" / "artifacts.jsonl").read_text()  # not ended yet
    assert not (program / "evidence/E0001/hatteras-1001.json").exists()


def test_inputs_must_come_from_the_data_folder(program, tmp_path):
    (tmp_path / "elsewhere.txt").write_text("x")
    assert "is not inside the program's data folder" in run(
        "submit", "--repo", program, "--host", "hatteras", "--experiment", "E0001",
        "--input", tmp_path / "elsewhere.txt", "--", "true")


def test_reserved_tree_names_are_refused(program):
    assert "reserved: out" in run("submit", "--repo", program, "--host", "hatteras",
                                  "--experiment", "E0001", "--tree", "out=main", "--", "true")


def test_uncommitted_path_source_is_refused(program, tools):
    (tools / "hello.txt").write_text("changed\n")
    assert "commit first, since the job uses tools" in run(
        "submit", "--repo", program, "--host", "hatteras", "--experiment", "E0001", "--", "true")


def other_repo(program, where):
    """A separate git repository, as grapenuts is to sequel."""
    repo = where / "other"
    repo.mkdir(parents=True)
    git(repo, "init", "-q")
    (repo / "README").write_text("other code\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "other")
    return repo


def test_another_repository_from_the_data_folder(program, capsys):
    other = other_repo(program, program.parent / "demo-data")
    assert run("submit", "--repo", program, "--host", "hatteras", "--experiment", "E0001",
               "--tree", f"other={other}:main", "--", "bash", "-c",
               "cat ../other/README; git -C ../other branch --show-current") == 0
    job = cluster.load_jobs(config.load(program))[0]
    assert job["trees"]["other"] == {"repo": str(other.resolve()), "branch": "main",
                                     "commit": git(other, "rev-parse", "HEAD").strip()}
    assert run("jobs", "--repo", program) == 0
    log = (program.parent / "demo-data/mirror/E0001/hatteras-1001/slurm-1001.out").read_text()
    assert log.split() == ["other", "code", "main"]


def test_another_repository_outside_the_data_folder_is_refused(program, tmp_path):
    other = other_repo(program, tmp_path / "elsewhere")
    assert "is not in the program's data folder" in run(
        "submit", "--repo", program, "--host", "hatteras", "--experiment", "E0001",
        "--tree", f"other={other}:main", "--", "true")


def test_another_repository_with_uncommitted_changes_is_refused(program):
    other = other_repo(program, program.parent / "demo-data")
    (other / "README").write_text("changed\n")
    assert "commit first, since the job runs other's committed code" in run(
        "submit", "--repo", program, "--host", "hatteras", "--experiment", "E0001",
        "--tree", f"other={other}:", "--", "true")


def test_job_for_another_host_than_registered_is_refused(program):
    registration = dict(REGISTRATION, experiment_id="E0002", host="local")
    with (program / "ledger" / "experiments.jsonl").open("a") as ledger:
        ledger.write(json.dumps(registration) + "\n")
    git(program, "commit", "-q", "-am", "E0002 on the Mac")
    assert "E0002 is registered to run on local, not hatteras" in run(
        "submit", "--repo", program, "--host", "hatteras", "--experiment", "E0002", "--", "true")


def test_registration_may_name_its_host():
    from roborobo.records import schema_errors
    text = "long enough to be a real sentence"
    registration = dict(REGISTRATION, host="hatteras", hypothesis=text, method=text,
                        judged_by=text, falsified_if=text)
    assert schema_errors(registration, "experiment.schema.json") == []
    assert schema_errors(dict(registration, host=""), "experiment.schema.json")


def test_parse_sacct():
    rows = cluster.parse_sacct("12|CANCELLED by 501|0:15|00:01:00|60|\n"
                               "13|OUT_OF_MEMORY|0:125|01:00:00|14400|c01\n")
    assert rows["12"]["state"] == "CANCELLED" and rows["12"]["cpu_hours"] == 0.017
    assert rows["13"] == {"state": "OUT_OF_MEMORY", "exit_code": "0:125",
                          "elapsed": "01:00:00", "cpu_hours": 4.0, "nodes": "c01"}
