"""The ``program`` command.

    program new DIR --name NAME --title TITLE --scientist WHO --data-dir PATH
    program apply     [--repo DIR] [-m WHY] [--yes]
                                     after editing your files: check, re-render,
                                     commit, approve and push, in one go (human only)
    program settings  [--repo DIR]   every setting in force, and where it comes from
    program sync      [--repo DIR] [--yes]   re-render template-owned files
    program approve   [--repo DIR]   record the scientist's approval (human only)
    program check     [--repo DIR]   fail loudly if a rule didn't hold
    program map       [--repo DIR]   write the program map, an HTML page
    program run-night [--repo DIR] [--night YYYY-MM-DD] [--line L0001 ...] [--dry-run]
                                     run tonight's lines, one at a time
    program next-id E|C|D|B|L|T|A [--repo DIR]
    program submit --host H --experiment E [--rev REV] [--tree NAME=REV ...]
                   [--input PATH ...] [--time T] [--mem M] [--cpus N] [--repo DIR]
                   -- COMMAND...                run a job on a cluster
    program jobs      [--repo DIR]   check jobs in flight; record the ones that ended
    program record PATH [--experiment E] [--line L] [--input REF ...] [--note TEXT]
                                     record a data folder here (or its new manifest)
    program delete A0123 --reason TEXT   delete a data folder, here or on a cluster
    program cancel JOB --reason TEXT   cancel a job in flight on a cluster
    program move A0123 --host H        move a data folder here to a cluster, verified
    program fetch A0123[:PATH] [--max-mb N]   copy cluster data into tmp/fetch/ to look at
    program wake --line L --in-minutes N | --at TIME --reason TEXT
                                     under the service: start a line again later
    program serve --repo DIR [--repo DIR ...] [--state DIR] [--poll-minutes N] [--once]
                                     the always-on service: run lines when there is work
    program serve --resume NAME [--state DIR]   let a paused program run again
"""

from __future__ import annotations

import argparse
import difflib
import os
import subprocess
import sys
import tomllib
from datetime import date, datetime, timedelta
from pathlib import Path

from roborobo import ROOT, artifacts, cluster, config, mapview, night, render, service, service_api
from roborobo.approvals import NotReady, approve, human_files, ready
from roborobo.checks import check_program
from roborobo.config import CONFIG
from roborobo.gitutil import git
from roborobo.records import next_id

DEFAULT_SCHEDULE = {"session_start": "23:00", "session_end": "05:00",
                    "checker_minutes": "20", "debrief": "07:00"}


def cmd_new(args) -> int:
    repo = args.dir.expanduser().resolve()
    if repo.exists() and any(repo.iterdir()):
        raise SystemExit(f"{repo} is not empty; for an existing repository write "
                         f"{CONFIG} by hand and run `program sync`")
    repo.mkdir(parents=True, exist_ok=True)
    (repo / CONFIG).write_text(config.render_config(
        args.name, args.title, args.scientist, args.data_dir, DEFAULT_SCHEDULE,
        args.timezone))
    program = config.load(repo)
    render.write_template_owned(program)
    render.write_missing_seeded(program)
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", f"Start program {args.name} from RoboRobo's template")
    print(f"Created {repo}. Next: write DIRECTION.md, BRIEF.md, budgets.yaml and the "
          "referee, add a remote, then run `program approve`.")
    return 0


def roborobo_is_current() -> None:
    """Stop unless this RoboRobo has everything its main branch has. The
    template and the checks come from whichever checkout runs the command:
    an old branch left checked out here once rendered a program's CLAUDE.md
    from a stale template and silently dropped two of the agents' rules."""
    if not (ROOT / ".git").exists():
        return
    if not os.environ.get("ROBOROBO_NO_FETCH"):
        fetched = subprocess.run(["git", "-C", str(ROOT), "fetch", "-q", "origin"],
                                 capture_output=True, text=True, timeout=60)
        if fetched.returncode != 0:
            print(f"warning: couldn't reach RoboRobo's remote to see if {ROOT} is current "
                  f"({fetched.stderr.strip()[:120]}); going by what it last knew", file=sys.stderr)
    known = git(ROOT, "rev-parse", "-q", "--verify", "refs/remotes/origin/main", check=False).strip()
    if not known:
        return
    behind = int(git(ROOT, "rev-list", "--count", "HEAD..origin/main").strip())
    if behind:
        branch = git(ROOT, "rev-parse", "--abbrev-ref", "HEAD").strip()
        raise SystemExit(
            f"RoboRobo in {ROOT} is on `{branch}`, {behind} commit(s) behind its main branch. "
            "Its template and checks are out of date, so nothing was changed.\n"
            f"Update it first:  git -C {ROOT} switch main && git -C {ROOT} pull")


def own_folder(program) -> None:
    """Stop if this is a line's worktree: the scientist's commands act on the
    program's own folder."""
    if program.repo != program.home:
        raise SystemExit(f"{program.repo} is a line's worktree, not the program's own folder. "
                         f"Run this with `--repo {program.home}`.")


def sync(program, yes: bool) -> list[str]:
    """Show what re-rendering would change, ask before it removes text, then
    write. Returns the files it changed, created or removed."""
    todo = render.pending(program)
    losing = []
    for path, (old, new) in todo.items():
        if old is None:
            print(f"will create {path}")
            continue
        diff = [row for row in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="",
                                                    n=0) if not row.startswith(("---", "+++", "@@"))]
        gone = [row for row in diff if row.startswith("-")]
        print(f"will update {path}: {sum(row.startswith('+') for row in diff)} line(s) added, "
              f"{len(gone)} removed")
        for row in diff[:40]:
            print(f"    {row}")
        if len(diff) > 40:
            print(f"    ... and {len(diff) - 40} more changed line(s)")
        if gone:
            losing.append(path)
    if losing and not yes:
        if not sys.stdin.isatty():
            raise SystemExit("This would remove text from " + ", ".join(losing) + " (shown above). "
                             "Nothing was changed. If that is right, run again with --yes.")
        if input(f"Remove text from {', '.join(losing)} as shown? [y/N] ").strip().lower() != "y":
            raise SystemExit("Nothing was changed.")
    changed = render.write_template_owned(program)
    created = render.write_missing_seeded(program)
    removed = render.remove_retired(program)
    for path in changed:
        print(f"updated {path}")
    for path in created:
        print(f"created {path} (fill it in)")
    for path in removed:
        print(f"removed {path} (RoboRobo no longer uses it)")
    if not changed and not created and not removed:
        print("template-owned files already match")
    return [*changed, *created, *removed]


def cmd_sync(args) -> int:
    program = config.load(args.repo)
    own_folder(program)
    roborobo_is_current()
    sync(program, args.yes)
    return 0


def cmd_approve(args) -> int:
    program = config.load(args.repo)
    roborobo_is_current()
    try:
        tag = approve(program, args.remote)
    except NotReady as why:
        raise SystemExit(f"Not approved; nothing was changed. {why}") from None
    print(f"approved and pushed {tag}")
    return 0


def cmd_apply(args) -> int:
    """After editing program.toml, budgets.yaml, DIRECTION.md or another of the
    scientist's files: everything it takes for the change to be in force."""
    program = config.load(args.repo)
    own_folder(program)
    roborobo_is_current()
    repo, remote = program.repo, args.remote
    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
    git(repo, "fetch", "-q", remote, check=False)
    if git(repo, "rev-parse", "-q", "--verify", f"refs/remotes/{remote}/{branch}", check=False).strip():
        behind = int(git(repo, "rev-list", "--count", f"HEAD..{remote}/{branch}").strip())
        if behind:
            pulled = subprocess.run(["git", "-C", str(repo), "pull", "-q", "--no-rebase", "--no-edit",
                                     remote, branch], capture_output=True, text=True)
            if pulled.returncode != 0:
                raise SystemExit(f"Couldn't bring this folder up to date with {remote}/{branch} "
                                 f"({behind} commit(s) behind); nothing else was done.\n"
                                 + (pulled.stderr.strip() or pulled.stdout.strip())[:600])
            print(f"pulled {behind} commit(s) from {remote}/{branch}")
            program = config.load(args.repo)
    rendered = sync(program, args.yes)
    mine = [row[3:] for row in git(repo, "status", "--porcelain", "--", *human_files(program)).splitlines()]
    files = sorted({*mine, *(path for path in rendered if (repo / path).exists())})
    gone = [path for path in rendered if not (repo / path).exists()]
    if files or gone:
        git(repo, "add", "-A", "--", *files, *gone)
        staged = git(repo, "diff", "--cached", "--name-only").split()
        if staged:
            why = args.message or f"{program.scientist} changed {', '.join(mine) or 'the rendered files'}"
            git(repo, "commit", "-q", "-m", why, "--", *staged)
            print(f"committed: {', '.join(staged)}")
    try:
        ready(program, remote)
        tag = approve(program, remote)
    except NotReady as why:
        raise SystemExit(f"Committed, but not approved: {why}") from None
    print(f"approved and pushed {tag}. The service takes it in at its next look.")
    return 0


def cmd_settings(args) -> int:
    """Every setting in force, and whether program.toml sets it or it is the default."""
    program = config.load(args.repo)
    written = tomllib.loads((program.repo / CONFIG).read_text())

    def show(section: str, values: dict) -> None:
        print(f"[{section}]")
        for key, value in values.items():
            source = "program.toml" if key in written.get(section, {}) else "default"
            print(f"  {key} = {value!r:<40} ({source})")

    show("runs", program.runs)
    show("service", program.service)
    show("schedule", program.schedule)
    for name, host in program.hosts.items():
        print(f"[hosts.{name}]")
        for key, value in vars(host).items():
            if value not in (None, "", {}, []):
                print(f"  {key} = {value!r}")
    print(f"\nEdit {program.repo / CONFIG}, then run `program apply --repo {program.repo}`.")
    return 0


def cmd_check(args) -> int:
    problems, notes = check_program(config.load(args.repo), args.remote)
    if (ROOT / ".git").exists() and git(ROOT, "rev-parse", "-q", "--verify",
                                        "refs/remotes/origin/main", check=False).strip():
        behind = int(git(ROOT, "rev-list", "--count", "HEAD..origin/main").strip())
        if behind:  # as of its last fetch: enough to say the template check can't be trusted
            notes.append(f"RoboRobo in {ROOT} is {behind} commit(s) behind its main branch: "
                         "what this check says about rendered files is out of date")
    for note in notes:
        print(note)
    if problems:
        print(f"\nprogram check FAILED ({len(problems)}):")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("program check passed")
    return 0


def cmd_map(args) -> int:
    print(mapview.write(config.load(args.repo), args.out, args.nights))
    return 0


def cmd_run_night(args) -> int:
    program = config.load(args.repo)
    when = args.night or night.night_of(program, datetime.now())
    code, text = night.run_night(program, when, args.line, args.dry_run)
    print(text, end="")
    return code


def cmd_next_id(args) -> int:
    program = config.load(args.repo)
    for _ in range(args.count):
        print(next_id(program, args.letter))
    return 0


def cmd_submit(args) -> int:
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    job = cluster.submit(config.load(args.repo), args.host, args.experiment, command,
                         args.rev, args.time, args.mem, args.cpus, args.tree or [],
                         args.input or [])
    print(f"submitted {job['experiment_id']} as job {job['job_id']} on {job['host']} "
          f"(commit {job['commit'][:10]}, {job['run_dir']})")
    return 0


def cmd_jobs(args) -> int:
    report = cluster.refresh(config.load(args.repo))
    print(cluster.describe(report), end="")
    return 1 if report.problems else 0


def cmd_record(args) -> int:
    program = config.load(args.repo)
    if args.backfill:
        for path in artifacts.unrecorded(program):
            aid, _ = artifacts.record_local(program, path.rstrip("/"), by=args.by,
                                            provenance="backfilled",
                                            note="recorded after the fact; provenance unknown")
            print(f"{aid} {path}")
        return 0
    if not args.path:
        raise SystemExit("give a folder to record, or --backfill")
    aid, what = artifacts.record_local(program, args.path, args.experiment, args.line,
                                       args.input or [], args.note, args.by)
    print(f"{what} {aid} for {artifacts.local_rel(program, args.path)}; commit the ledger")
    return 0


def cmd_delete(args) -> int:
    where = artifacts.delete(config.load(args.repo), args.artifact, args.reason, args.by)
    print(f"deleted {args.artifact} ({where}); commit the ledger")
    return 0


def cmd_cancel(args) -> int:
    job = cluster.cancel(config.load(args.repo), args.job, args.reason)
    print(f"asked {job['host']} to cancel job {job['job_id']} ({job['experiment_id']}); "
          "`program jobs` records it once it has ended")
    return 0


def cmd_move(args) -> int:
    where = artifacts.move(config.load(args.repo), args.artifact, args.host, args.by)
    print(f"moved {args.artifact} to {where}, verified file by file; commit the ledger")
    return 0


def cmd_fetch(args) -> int:
    print(artifacts.fetch(config.load(args.repo), args.ref, args.max_mb))
    return 0


def cmd_wake(args) -> int:
    database = os.environ.get("ROBOROBO_IDS")
    if not database:
        raise SystemExit("timers belong to the always-on service; this program isn't running "
                         "under it here")
    program = config.load(args.repo)
    if args.at:
        due = datetime.fromisoformat(args.at)
        due = due if due.tzinfo else due.astimezone()
    else:
        due = service.now_utc() + timedelta(minutes=args.in_minutes)
    service.set_timer(Path(database), program, args.line, due, args.reason)
    print(f"{args.line} will be started at {service.clock(program, due)} on "
          f"{due.astimezone():%b %-d}: {args.reason}")
    return 0


def cmd_serve(args) -> int:
    state = args.state.expanduser()
    if args.resume:
        conn = service.connect(state / "service.db")
        if not service.resume(conn, args.resume):
            raise SystemExit(f"{args.resume} isn't paused")
        print(f"{args.resume} will run again at the next look")
        return 0
    if not args.repo:
        raise SystemExit("give at least one --repo")
    service.serve([r.expanduser() for r in args.repo], state, args.poll_minutes, args.once,
                  args.dashboard_host, args.dashboard_port, args.api_port)
    return 0


def main(argv=None) -> None:
    args_in = list(sys.argv[1:] if argv is None else argv)
    if (os.environ.get("ROBOROBO_SERVICE_URL") and os.environ.get("ROBOROBO_RUN_TOKEN")
            and args_in
            and args_in[0] in service_api.FORWARDED):
        # An agent pod holds no keys: the service runs this command for it.
        sys.exit(service_api.forward(args_in))
    ap = argparse.ArgumentParser(prog="program", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="command", required=True)
    new = sub.add_parser("new", help="create a program repository from the template")
    new.add_argument("dir", type=Path)
    new.add_argument("--name", required=True)
    new.add_argument("--title", required=True)
    new.add_argument("--scientist", required=True,
                     help="who steers the program, as the agent should call them")
    new.add_argument("--data-dir", required=True,
                     help="where large outputs go, outside git")
    new.add_argument("--timezone", default="America/New_York")
    new.set_defaults(func=cmd_new)
    for name, func, help_text in (
            ("apply", cmd_apply, "after editing your files: check, re-render, commit, approve "
                                 "and push (human only)"),
            ("settings", cmd_settings, "every setting in force, and where it comes from"),
            ("sync", cmd_sync, "re-render template-owned files"),
            ("approve", cmd_approve, "record approval of human-only files (human only)"),
            ("check", cmd_check, "check that the program's rules held")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--repo", type=Path, default=Path.cwd())
        if name in ("apply", "approve", "check"):
            p.add_argument("--remote", default="origin")
        if name in ("apply", "sync"):
            p.add_argument("--yes", action="store_true",
                           help="go ahead even where re-rendering removes text (it is shown)")
        if name == "apply":
            p.add_argument("-m", "--message", default=None, help="why, for the commit")
        p.set_defaults(func=func)
    pmap = sub.add_parser("map", help="write the program map, an HTML page built from the records")
    pmap.add_argument("--repo", type=Path, default=Path.cwd())
    pmap.add_argument("--out", type=Path, default=None,
                      help="where to write it (default: <data_dir>/map/index.html)")
    pmap.add_argument("--nights", type=int, default=14,
                      help="how many of the latest nights the map shows as columns")
    pmap.set_defaults(func=cmd_map)
    rn = sub.add_parser("run-night", help="run tonight's lines one at a time, each "
                        "followed by the checker")
    rn.add_argument("--repo", type=Path, default=Path.cwd())
    rn.add_argument("--night", type=date.fromisoformat, default=None,
                    help="the evening the night starts (default: tonight, or last night "
                         "before the session's end)")
    rn.add_argument("--line", action="append", default=None,
                    help="run only this planned line (repeatable)")
    rn.add_argument("--dry-run", action="store_true",
                    help="say which lines would run, and why, without running them")
    rn.set_defaults(func=cmd_run_night)
    nid = sub.add_parser("next-id", help="next free ledger id")
    nid.add_argument("letter", choices=["E", "C", "D", "B", "L", "T", "A"])
    nid.add_argument("--repo", type=Path, default=Path.cwd())
    nid.add_argument("--count", type=int, default=1, choices=range(1, 51), metavar="N",
                     help="hand out N ids, one per line (never count on from one by hand)")
    nid.set_defaults(func=cmd_next_id)
    sj = sub.add_parser("submit", help="run a job on a cluster in program.toml [hosts]")
    sj.add_argument("--repo", type=Path, default=Path.cwd())
    sj.add_argument("--host", required=True)
    sj.add_argument("--experiment", required=True, help="the registered experiment it serves")
    sj.add_argument("--rev", default="HEAD", help="the commit whose code runs (default HEAD)")
    sj.add_argument("--tree", action="append", metavar="NAME=REV",
                    help="also check out REV of this repository at ../NAME, e.g. "
                         "engine=method/nudge, or NAME=PATH:REV for another git "
                         "repository in the data folder (repeatable)")
    sj.add_argument("--input", action="append", metavar="REF",
                    help="a recorded artifact, or part of one, the job starts from: "
                         "A0123[:path] or a path in the data folder; it lands in "
                         "$ROBOROBO_IN (repeatable)")
    sj.add_argument("--time", help="Slurm time limit, e.g. 6:00:00 (default: the host's)")
    sj.add_argument("--mem", help="memory, e.g. 16G (default: the host's)")
    sj.add_argument("--cpus", type=int, help="CPUs per task (default: the host's)")
    sj.add_argument("command", nargs=argparse.REMAINDER,
                    help="after --: the command, run from the code's top folder")
    sj.set_defaults(func=cmd_submit)
    jb = sub.add_parser("jobs", help="check jobs in flight, sync their outputs into "
                        "<data_dir>/runs/, and record the ones that ended")
    jb.add_argument("--repo", type=Path, default=Path.cwd())
    jb.set_defaults(func=cmd_jobs)
    actor = {"choices": ["agent", "human"], "default": "agent",
             "help": "who is doing this (default agent)"}
    rc = sub.add_parser("record", help="record a data folder here as an artifact, or a new "
                        "manifest for one already recorded")
    rc.add_argument("path", nargs="?", help="a folder in the data folder, e.g. runs/E0101")
    rc.add_argument("--repo", type=Path, default=Path.cwd())
    rc.add_argument("--experiment", help="default: from a runs/E0123 path")
    rc.add_argument("--line", help="default: the experiment's line")
    rc.add_argument("--input", action="append", metavar="REF",
                    help="an artifact it was made from: A0123[:path] (repeatable)")
    rc.add_argument("--note")
    rc.add_argument("--by", **actor)
    rc.add_argument("--backfill", action="store_true",
                    help="record everything unrecorded in the data folder, provenance unknown")
    rc.set_defaults(func=cmd_record)
    dl = sub.add_parser("delete", help="delete a data folder, here or on a cluster, and "
                        "record it")
    dl.add_argument("artifact")
    dl.add_argument("--reason", required=True)
    dl.add_argument("--repo", type=Path, default=Path.cwd())
    dl.add_argument("--by", **actor)
    dl.set_defaults(func=cmd_delete)
    cn = sub.add_parser("cancel", help="cancel a job in flight on a cluster")
    cn.add_argument("job", help="a job id from `program jobs`, e.g. 164647 or hatteras-164647")
    cn.add_argument("--reason", required=True)
    cn.add_argument("--repo", type=Path, default=Path.cwd())
    cn.set_defaults(func=cmd_cancel)
    mv = sub.add_parser("move", help="move a data folder from this machine to a cluster: "
                        "copy, verify every file, record, then delete here")
    mv.add_argument("artifact")
    mv.add_argument("--host", required=True)
    mv.add_argument("--repo", type=Path, default=Path.cwd())
    mv.add_argument("--by", **actor)
    mv.set_defaults(func=cmd_move)
    ft = sub.add_parser("fetch", help="copy a cluster artifact, or part of it, into "
                        "tmp/fetch/ to look at; emptied after each run")
    ft.add_argument("ref", metavar="A0123[:PATH]")
    ft.add_argument("--repo", type=Path, default=Path.cwd())
    ft.add_argument("--max-mb", type=int, default=None,
                    help="refuse anything bigger (default: the host's fetch_max_mb)")
    ft.set_defaults(func=cmd_fetch)
    wk = sub.add_parser("wake", help="under the service: start a line again at a time you "
                        "choose, e.g. to collect a job")
    wk.add_argument("--line", required=True)
    when = wk.add_mutually_exclusive_group(required=True)
    when.add_argument("--in-minutes", type=float)
    when.add_argument("--at", help="a time, e.g. 2026-11-24T06:00")
    wk.add_argument("--reason", required=True)
    wk.add_argument("--repo", type=Path, default=Path.cwd())
    wk.set_defaults(func=cmd_wake)
    sv = sub.add_parser("serve", help="the always-on service: look at each program every few "
                        "minutes and run lines that have new events")
    sv.add_argument("--repo", type=Path, action="append",
                    help="a program repository to serve (repeatable)")
    sv.add_argument("--state", type=Path, default=Path("~/.roborobo"),
                    help="where the service keeps its database and status.md")
    sv.add_argument("--poll-minutes", type=float, default=5)
    sv.add_argument("--once", action="store_true", help="look once and stop")
    sv.add_argument("--resume", metavar="NAME[:LINE]",
                    help="let a paused program (sequel) or line (sequel:L0019) run again")
    sv.add_argument("--dashboard-host", default="127.0.0.1",
                    help="where the dashboard listens (0.0.0.0 in a pod)")
    sv.add_argument("--dashboard-port", type=int, default=8080,
                    help="the dashboard's port; 0 for no dashboard")
    sv.add_argument("--api-port", type=int, default=0,
                    help="where agent pods send submit/jobs/fetch (0: no agent pods)")
    sv.set_defaults(func=cmd_serve)
    args = ap.parse_args(argv)
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
