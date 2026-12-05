"""Data artifacts: what runs produced, where it lives, where it came from, and
what was destroyed.

Everything in a program's data folder is one of four kinds:

- **data**: what runs produce. A data folder is a job's run folder on a
  cluster, or a folder in the data folder here (normally
  ``runs/<experiment>/``). Every data folder is an *artifact*: a record in
  ``ledger/artifacts.jsonl`` and a manifest of its files (sha256, bytes,
  path) in ``ledger/manifests/<id>-<n>.tsv``.
- **scratch**: ``tmp/``, including ``tmp/fetch/``, where ``program fetch``
  puts copies of cluster data to look at. Never recorded; the night runner
  empties ``tmp/fetch/`` after every run.
- **code**: git repositories (method worktrees, clones of other code).
  Versioned already, so not recorded here.
- **operational**: ``jobs/``, ``logs/``, ``map/``, ``mirror/`` (small files
  copied from cluster artifacts) and files directly in ``runs/`` (such as
  ``active.jsonl``).

``program check`` fails on anything in the data folder that is none of these,
and on a recorded local artifact that disappeared without ``program delete``.
Cluster artifacts are recorded by ``program jobs`` when their job ends.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import os
import re
import shlex
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from roborobo.config import Program
from roborobo.gitutil import git, show
from roborobo.records import next_id, schema_errors

LEDGER_FILE = "ledger/artifacts.jsonl"
MANIFESTS = "ledger/manifests"
LOCAL = "local"  # the default name of the machine a process runs on


def here() -> str:
    """The host this process runs on: ``local`` (the scientist's computer)
    unless ``ROBOROBO_HOST`` names another, such as ``sterling`` for the
    service. Data recorded on one machine is only checked on that machine."""
    return os.environ.get("ROBOROBO_HOST", LOCAL)
# checker/ is the checker's own scratch (CHECKER.md sends it there): not data, and
# a check that failed on it paused the line the checker had just reviewed.
OPERATIONAL = {"tmp", "logs", "map", "jobs", "mirror", "checker"}
IGNORED = {".DS_Store"}
ARTIFACT_REF = re.compile(r"(A\d{4})(?::(.*))?")
# Cited artifacts can't be deleted: the formal citations are claims and
# experiment outcomes.
CITING = ("ledger/claims.jsonl", "ledger/experiments.jsonl")

# Runs here or on a cluster's login node (Python 3.9 there): prints one line
# per file, "sha256<TAB>bytes<TAB>path relative to ROOT", sorted by path.
MANIFEST_SCRIPT = """\
import hashlib, os, sys
root = sys.argv[1]
targets = sys.argv[2:] or ["."]
rows = []
for target in targets:
    start = os.path.join(root, target)
    if os.path.isfile(start):
        walk = [(os.path.dirname(start), [], [os.path.basename(start)])]
    elif os.path.isdir(start):
        walk = os.walk(start)
    else:
        continue
    for folder, dirs, files in walk:
        for name in files:
            if name == ".DS_Store":
                continue
            full = os.path.join(folder, name)
            if os.path.islink(full) or not os.path.isfile(full):
                continue
            digest = hashlib.sha256()
            with open(full, "rb") as handle:
                for chunk in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(chunk)
            rows.append((os.path.relpath(full, root), digest.hexdigest(), os.path.getsize(full)))
for rel, digest, size in sorted(rows):
    print(digest + "\\t" + str(size) + "\\t" + rel)
"""


def now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def data_dir(program: Program) -> Path:
    return Path(program.data_dir).expanduser()


# --- the records ---------------------------------------------------------------

def load(program: Program) -> list[dict]:
    path = program.repo / LEDGER_FILE
    if not path.exists():
        raise SystemExit(f"{LEDGER_FILE} is missing; run `program sync`")
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def fold(records: list[dict]) -> dict[str, dict]:
    """Each artifact's current state: its created record with later manifests
    applied, ``revisions`` counted, and ``deleted`` set once it is gone."""
    state: dict[str, dict] = {}
    for record in records:
        aid = record["artifact_id"]
        if record["record"] == "created":
            state[aid] = {**record, "revisions": 1}
        elif aid in state:
            if record["record"] == "updated":
                state[aid].update({k: record[k] for k in
                                   ("files", "bytes", "manifest", "manifest_sha256")})
                # A later record may also correct which experiment and line the
                # data belongs to (an experiment renumbered after its jobs ran).
                state[aid].update({k: record[k] for k in ("experiment_id", "line_id")
                                   if k in record})
                state[aid]["revisions"] += 1
            elif record["record"] == "moved":
                state[aid].update(host=record["host"], path=record["path"])
                if "manifest" in record:
                    state[aid].update({k: record[k] for k in
                                       ("files", "bytes", "manifest", "manifest_sha256")})
                    state[aid]["revisions"] += 1
            else:
                state[aid]["deleted"] = record
    return state


def live(program: Program) -> dict[str, dict]:
    return {aid: a for aid, a in fold(load(program)).items() if "deleted" not in a}


def append(program: Program, record: dict) -> None:
    errors = schema_errors(record, "artifact.schema.json")
    if errors:
        raise RuntimeError(f"artifact record doesn't validate: {'; '.join(errors)}")
    with (program.repo / LEDGER_FILE).open("a") as ledger:
        ledger.write(json.dumps(record) + "\n")


def write_manifest(program: Program, aid: str, revision: int, text: str) -> dict:
    rel = f"{MANIFESTS}/{aid}-{revision}.tsv"
    path = program.repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    rows = [line.split("\t") for line in text.splitlines() if line]
    return {"files": len(rows), "bytes": sum(int(row[1]) for row in rows), "manifest": rel,
            "manifest_sha256": hashlib.sha256(text.encode()).hexdigest()}


def local_manifest(root: Path, targets: list[str] = ()) -> str:
    done = subprocess.run([sys.executable, "-", str(root), *targets], input=MANIFEST_SCRIPT,
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"making the manifest of {root} failed: {done.stderr.strip()}")
    return done.stdout


def registered_line(program: Program, experiment: str | None) -> str | None:
    if not experiment:
        return None
    path = program.repo / "ledger" / "experiments.jsonl"
    for line in path.read_text().splitlines():
        record = json.loads(line) if line.strip() else {}
        if record.get("experiment_id") == experiment and record.get("record") == "registration":
            return record.get("line_id")
    return None


# --- local artifacts ------------------------------------------------------------

def local_rel(program: Program, path: Path | str) -> str:
    """A path in the data folder, relative to it; fails for anything else."""
    root = data_dir(program).resolve()
    full = Path(path).expanduser()
    full = (full if full.is_absolute() else root / full).resolve()
    if not full.is_relative_to(root) or full == root:
        raise SystemExit(f"{full} is not inside the program's data folder {root}")
    return full.relative_to(root).as_posix()


def check_data_path(program: Program, rel: str) -> None:
    root = data_dir(program)
    top = rel.split("/")[0]
    if top in OPERATIONAL:
        raise SystemExit(f"{rel} is in {top}/, which holds {'scratch' if top == 'tmp' else 'operational state'}, "
                         "not data")
    parts = rel.split("/")
    for depth in range(1, len(parts) + 1):
        if (root.joinpath(*parts[:depth]) / ".git").exists():
            raise SystemExit(f"{rel} is in a git repository, which is code, not data")


def record_local(program: Program, path: Path | str, experiment: str | None = None,
                 line: str | None = None, inputs: list[str] = (), note: str | None = None,
                 by: str = "agent", provenance: str = "recorded") -> tuple[str, str]:
    """Record a local data folder (or a new manifest for one already recorded).
    Returns its id and whether it was created or updated."""
    rel = local_rel(program, path)
    full = data_dir(program) / rel
    if not full.exists():
        raise SystemExit(f"{full} does not exist")
    check_data_path(program, rel)
    current = live(program)
    same = [a for a in current.values() if a["host"] == here() and a["path"] == rel]
    overlap = [a for a in current.values() if a["host"] == here() and a["path"] != rel and
               (rel.startswith(a["path"] + "/") or a["path"].startswith(rel + "/"))]
    if overlap:
        raise SystemExit(f"{rel} overlaps {', '.join(a['artifact_id'] + ' (' + a['path'] + ')' for a in overlap)}; "
                         "an artifact can't contain another")
    text = local_manifest(full)
    if same:
        artifact = same[0]
        aid = artifact["artifact_id"]
        record = {"record": "updated", "artifact_id": aid, "at": now(), "by": by,
                  **write_manifest(program, aid, artifact["revisions"] + 1, text)}
        if note:
            record["note"] = note
        append(program, record)
        return aid, "updated"
    match = re.match(r"runs/(E\d{4})(/|$)", rel)
    experiment = experiment or (match[1] if match else None)
    line = line or registered_line(program, experiment)
    aid = next_id(program, "A")
    record = {"record": "created", "artifact_id": aid, "at": now(), "by": by, "host": here(),
              "path": rel, "provenance": provenance}
    if experiment:
        record["experiment_id"] = experiment
    if line:
        record["line_id"] = line
    if inputs:
        record["inputs"] = [resolve_input(program, ref)["record"] for ref in inputs]
    if note:
        record["note"] = note
    record.update(write_manifest(program, aid, 1, text))
    append(program, record)
    return aid, "created"


def recorded_elsewhere(program: Program) -> set[str]:
    """Local data folders recorded on the program's other branches: main and
    every line's branch (roborobo.lines). The data folder is shared, so data a
    line recorded but hasn't merged yet is still data, not something another
    line's check should call unrecorded."""
    refs = git(program.repo, "for-each-ref", "--format=%(refname)", "refs/heads/",
               check=False).split()
    paths: set[str] = set()
    for ref in refs:
        if not (ref.startswith("refs/heads/line/") or ref in ("refs/heads/main",
                                                             "refs/heads/master")):
            continue
        text = show(program.repo, ref, LEDGER_FILE)
        if not text:
            continue
        records = [json.loads(line) for line in text.decode().splitlines() if line.strip()]
        paths |= {a["path"] for a in fold(records).values()
                  if "deleted" not in a and a["host"] == here()}
    return paths


RUN_FOLDER = re.compile(r"runs/(E\d{4})/")


def registered_experiments(program: Program) -> set[str]:
    path = program.repo / "ledger" / "experiments.jsonl"
    return {json.loads(row).get("experiment_id") for row in path.read_text().splitlines()
            if row.strip()}


def experiment_lines(program: Program) -> dict[str, str]:
    path = program.repo / "ledger" / "experiments.jsonl"
    rows = (json.loads(row) for row in path.read_text().splitlines() if row.strip())
    return {r["experiment_id"]: r.get("line_id") for r in rows if r.get("record") == "registration"}


def busy_lines(program: Program) -> set[str]:
    """Lines with a run in progress under the service (its database, when the
    check runs inside it): their data folders are still being written."""
    database = os.environ.get("ROBOROBO_IDS")
    if not database or not Path(database).exists():
        return set()
    conn = sqlite3.connect(database, timeout=60)
    try:
        return {row[0] for row in conn.execute(
            "SELECT line FROM runs WHERE program = ? AND ended IS NULL", (program.name,))}
    except sqlite3.OperationalError:  # a database without runs (ids only)
        return set()
    finally:
        conn.close()


def unrecorded(program: Program, artifacts: dict[str, dict] | None = None) -> list[str]:
    """Paths in the data folder that are not data, scratch, code or
    operational state: the folders and files no artifact covers. Doesn't
    descend into an uncovered folder; reports it whole."""
    root = data_dir(program)
    if not root.exists():
        return []
    artifacts = live(program) if artifacts is None else artifacts
    covered = {a["path"] for a in artifacts.values() if a["host"] == here()}
    covered |= recorded_elsewhere(program)
    found = []

    def walk(folder: Path, rel: str) -> None:
        for entry in sorted(os.scandir(folder), key=lambda e: e.name):
            path = f"{rel}/{entry.name}" if rel else entry.name
            if entry.name in IGNORED or path in covered:
                continue
            if not rel and entry.name in OPERATIONAL:
                continue
            if rel == "runs" and not entry.is_dir(follow_symlinks=False):
                continue  # operational files such as active.jsonl
            if (Path(entry.path) / ".git").exists():
                continue  # code: a git repository, or a link to one
            if entry.is_dir(follow_symlinks=False):
                holds_code = any((Path(child.path) / ".git").exists()
                                 for child in os.scandir(entry.path) if child.is_dir())
                if path == "runs" or holds_code or any(c.startswith(path + "/") for c in covered):
                    walk(Path(entry.path), path)
                else:
                    found.append(path + "/")
            else:
                found.append(path)

    walk(root, "")
    return found


def summary_of(folder: Path) -> tuple[int, int]:
    files = size = 0
    for current, _, names in os.walk(folder):
        for name in names:
            full = os.path.join(current, name)
            if name in IGNORED or os.path.islink(full):
                continue
            files += 1
            size += os.path.getsize(full)
    return files, size


def check(program: Program, records: list[dict]) -> tuple[list[str], list[str]]:
    """Problems and notes for program check."""
    problems, notes = [], []
    for record in records:
        if "manifest" not in record:
            continue
        path = program.repo / record["manifest"]
        if not path.exists():
            problems.append(f"{record['artifact_id']}: manifest {record['manifest']} is missing")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != record["manifest_sha256"]:
            problems.append(f"{record['artifact_id']}: manifest {record['manifest']} doesn't "
                            "match its recorded sha256")
    seen: set[str] = set()
    for record in records:
        aid = record["artifact_id"]
        if record["record"] == "created" and aid in seen:
            problems.append(f"{aid} is created twice")
        elif record["record"] != "created" and aid not in seen:
            problems.append(f"{aid} has a {record['record']} record before it is created")
        seen.add(aid)
    current = {aid: a for aid, a in fold(records).items() if "deleted" not in a}
    root = data_dir(program)
    for aid, artifact in current.items():
        if artifact["host"] != here():
            continue
        folder = root / artifact["path"]
        if not folder.exists():
            problems.append(f"{aid} ({artifact['path']}) is gone from the data folder but has no "
                            "deleted record; delete data with `program delete`")
            continue
        files, size = summary_of(folder) if folder.is_dir() else (1, folder.stat().st_size)
        if (files, size) != (artifact["files"], artifact["bytes"]):
            notes.append(f"{aid} ({artifact['path']}) changed since it was recorded "
                         f"({artifact['files']} files, {artifact['bytes']} bytes; now {files}, "
                         f"{size}); run `program record` on it when it is finished")
    missing = unrecorded(program, current)
    # Lines share the data folder. A run folder of an experiment this checkout
    # hasn't registered belongs to a line whose records aren't here yet (it is
    # running, or not merged): that line's own check answers for it.
    known = registered_experiments(program)
    others = [path for path in missing
              if (found := RUN_FOLDER.fullmatch(path)) and found[1] not in known]
    if others:
        notes.append("data of experiments registered on another line, not checked here: "
                     + ", ".join(others[:8]))
    missing = [path for path in missing if path not in others]
    # Nor does a check answer for a line that is running now: its run folder
    # is half written, and its own check records it when the run ends. On
    # Dec 2 two lines' merges failed on another line's folder, mid-run.
    busy, owner = busy_lines(program), experiment_lines(program)
    running = [path for path in missing
               if (found := RUN_FOLDER.fullmatch(path)) and owner.get(found[1]) in busy]
    if running:
        notes.append("data of lines running now, checked when their runs end: "
                     + ", ".join(running[:8]))
    missing = [path for path in missing if path not in running]
    if missing:
        shown = ", ".join(missing[:8]) + (f" and {len(missing) - 8} more" if len(missing) > 8 else "")
        notes.append(f"warning: the data folder has unrecorded data: {shown}. Record data "
                     "with `program record <folder>`; scratch goes in tmp/")
    return problems, notes


# --- inputs, fetch and delete ----------------------------------------------------

def resolve_input(program: Program, ref: str) -> dict:
    """An input given as ``A0123[:sub/path]`` or as a path in the data folder
    inside a recorded artifact. Returns the artifact, the part used, and the
    record to store."""
    current = live(program)
    match = ARTIFACT_REF.fullmatch(ref)
    if match:
        aid, sub = match[1], (match[2] or "").strip("/")
        if aid not in current:
            raise SystemExit(f"{aid} is not a live artifact")
        artifact = current[aid]
    else:
        rel = local_rel(program, ref)
        holders = [a for a in current.values() if a["host"] == here() and
                   (rel == a["path"] or rel.startswith(a["path"] + "/"))]
        if not holders:
            raise SystemExit(f"{rel} is not in a recorded artifact; record it first with "
                             "`program record`")
        artifact = holders[0]
        sub = rel[len(artifact["path"]):].strip("/")
    return {"artifact": artifact, "sub": sub,
            "record": {"artifact_id": artifact["artifact_id"], "path": sub}}


def located(artifact: dict, program: Program, sub: str = "") -> str:
    """Where an artifact (or a part of it) is, on its own host."""
    base = (str(data_dir(program) / artifact["path"]) if artifact["host"] == here()
            else artifact["path"])
    return f"{base}/{sub}" if sub else base


def cited(program: Program, aid: str) -> list[str]:
    pattern = re.compile(rf"\b{aid}\b")
    return [rel for rel in CITING if (program.repo / rel).exists() and
            pattern.search((program.repo / rel).read_text())]


def delete(program: Program, aid: str, reason: str, by: str = "agent") -> str:
    from roborobo import cluster
    current = live(program)
    if aid not in current:
        raise SystemExit(f"{aid} is not a live artifact")
    citing = cited(program, aid)
    if citing:
        raise SystemExit(f"{aid} is cited in {', '.join(citing)}; cited data can't be deleted")
    artifact = current[aid]
    if artifact["host"] != here() and by != "human":
        raise SystemExit(f"{aid} is on {artifact['host']}; deleting data on a cluster is "
                         f"{program.scientist}'s to do (`program delete {aid} --by human "
                         "--reason ...`)")
    where = located(artifact, program)
    if artifact["host"] == here():
        path = Path(where)
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
    else:
        h = cluster.host(program, artifact["host"])
        if h.kind == "pull":
            raise SystemExit(f"{aid} is on {h.name}, which the service can't reach; deleting "
                             f"data on a pull host isn't built yet, so it stays at {where}")
        cluster.remote(h, f"rm -rf {shlex.quote(where)}")
    append(program, {"record": "deleted", "artifact_id": aid, "at": now(), "by": by,
                     "reason": reason})
    return where


def move(program: Program, aid: str, host_name: str, by: str = "agent") -> str:
    """Move a data folder from this machine to a cluster: copy it, check every
    file there against a fresh manifest of the files here, record the move,
    and only then delete it here. Returns where it is now."""
    from roborobo import cluster
    current = live(program)
    if aid not in current:
        raise SystemExit(f"{aid} is not a live artifact")
    artifact = current[aid]
    if artifact["host"] != here():
        raise SystemExit(f"{aid} is on {artifact['host']}, not on this machine ({here()})")
    source = Path(located(artifact, program))
    if not source.is_dir():
        raise SystemExit(f"{source} is not a folder; only folders are moved")
    h = cluster.host(program, host_name)
    if h.kind != "slurm":
        raise SystemExit(f"{h.name} is a {h.kind} host; data is moved only to a Slurm cluster")
    dest = f"{h.workdir}/{program.name}/data/{aid}"
    q = shlex.quote
    if cluster.remote(h, f"if [ -e {q(dest)} ]; then echo yes; fi").strip():
        raise SystemExit(f"{dest} already exists on {h.name}; a move never overwrites")
    cluster.remote(h, f"mkdir -p {q(dest)}")
    cluster.rsync([f"{source}/", f"{h.ssh}:{dest}/"], f"copying {source} to {h.name}")
    here_text = local_manifest(source)
    there_text = cluster.remote(h, f"python3 - {q(dest)}", stdin=MANIFEST_SCRIPT.encode())
    if here_text != there_text:
        raise RuntimeError(f"{aid}: the copy in {dest} on {h.name} doesn't match the files in "
                           f"{source}; nothing was recorded or deleted")
    revision = artifact["revisions"] + 1
    record = {"record": "moved", "artifact_id": aid, "at": now(), "by": by, "host": h.name,
              "path": dest, "note": f"from {artifact['host']}:{artifact['path']}",
              **write_manifest(program, aid, revision, here_text)}
    append(program, record)
    shutil.rmtree(source)
    return f"{h.name}:{dest}"


def fetch(program: Program, ref: str, max_mb: int | None = None) -> Path:
    """Copy a cluster artifact, or part of one, into tmp/fetch/ to look at."""
    from roborobo import cluster
    match = ARTIFACT_REF.fullmatch(ref)
    if not match:
        raise SystemExit(f"{ref!r}: give an artifact id, optionally with a path in it: "
                         "A0123 or A0123:out/summary.json")
    found = resolve_input(program, ref)
    artifact, sub = found["artifact"], found["sub"]
    if artifact["host"] == here():
        raise SystemExit(f"{artifact['artifact_id']} is already here: {located(artifact, program, sub)}")
    h = cluster.host(program, artifact["host"])
    source = located(artifact, program, sub)
    limit = h.fetch_max_mb if max_mb is None else max_mb
    if h.kind == "pull":
        from roborobo import pull
        return pull.fetch(program, h, artifact, sub, limit)
    size = remote_mb(h, source)
    if size is None:
        raise SystemExit(f"{source} doesn't exist on {h.name}")
    if size > limit:
        raise SystemExit(f"{source} is {size} MB, over the limit of {limit} MB; fetch a part "
                         "of it, run the analysis as a job next to the data, or pass --max-mb")
    dest = data_dir(program) / "tmp" / "fetch" / artifact["artifact_id"] / sub
    dest.parent.mkdir(parents=True, exist_ok=True)
    cluster.rsync([f"{h.ssh}:{source}", str(dest)], f"fetching {source} from {h.name}")
    return dest


def remote_mb(h, path: str) -> int | None:
    from roborobo import cluster
    out = cluster.remote(h, f"if [ -e {shlex.quote(path)} ]; then du -sm {shlex.quote(path)} "
                            "| cut -f1; else echo none; fi").strip()
    return None if out == "none" else int(out)
