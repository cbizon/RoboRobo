"""Branch per line: each line runs in a worktree of its own, lines run in
parallel, and the service merges each clean run into main. Real git
worktrees and the stand-in agent from test_service."""

import json

import pytest

from test_agent_pods import post
from test_service import commit, conn, git, instruct, isolated_git, look, program, run, runs, served  # noqa: F401

from roborobo import config, lines, records, service, service_api
from roborobo.checks import check_program
from roborobo.render import template_drift


@pytest.fixture
def parallel(served):
    """The served program with two lines allowed at once."""
    toml = served / "program.toml"
    toml.write_text(toml.read_text().replace("min_minutes_between_runs = 0",
                                             "min_minutes_between_runs = 0\nmax_parallel_lines = 2"))
    assert run("apply", "--repo", served, "-m", "two lines at once") == 0
    git(served, "push", "-q", "origin", "main")
    return served


def both_lines(program):
    return instruct(program, "## L0001 Heater\n\n1. Is it the heater?\n\n"
                             "## L0003 Fan\n\n1. Does the fan matter?\n")


def test_two_lines_run_at_once_and_both_merge(parallel, tmp_path, monkeypatch):
    db = conn(tmp_path)
    look(parallel, db)
    monkeypatch.setenv("STAND_IN_MODE", "note")
    day = both_lines(parallel)
    look(parallel, db)
    assert sorted(r["line"] for r in runs(db)) == ["L0001", "L0003"]
    for lid in ("L0001", "L0003"):  # each ran in its own worktree, and was merged
        assert (parallel.parent / f"demo.{lid}" / ".git").exists()
        assert (parallel / "sessions" / f"{day}-{lid}.json").exists()
    notes = [json.loads(line) for line in (parallel / "ledger" / "lines.jsonl").read_text()
             .splitlines() if '"note"' in line]
    assert sorted(n["line_id"] for n in notes) == ["L0001", "L0003"]  # union kept both
    assert check_program(config.load(parallel))[0] == []  # first-parent append-only holds
    assert git(parallel, "rev-parse", "HEAD") == git(parallel, "rev-parse", "origin/main")


def test_two_lines_each_add_a_section_to_program_md(parallel, tmp_path, monkeypatch):
    """Nov 24: L0009 was paused because it and another line both added to
    PROGRAM.md. Each line's section is kept."""
    db = conn(tmp_path)
    look(parallel, db)
    monkeypatch.setenv("STAND_IN_MODE", "section")
    both_lines(parallel)
    notes = look(parallel, db)
    assert not [n for n in notes if n.startswith("paused")]
    text = (parallel / "PROGRAM.md").read_text()
    assert "Where L0001 stands" in text and "Where L0003 stands" in text
    assert "<<<<<<<" not in text
    assert git(parallel, "rev-parse", "HEAD") == git(parallel, "rev-parse", "origin/main")


def test_a_conflict_pauses_only_that_line(parallel, tmp_path, monkeypatch):
    db = conn(tmp_path)
    look(parallel, db)
    monkeypatch.setenv("STAND_IN_MODE", "same-file")
    both_lines(parallel)
    notes = look(parallel, db)
    paused = [n for n in notes if n.startswith("paused L")]
    assert len(paused) == 1 and "conflicts" in paused[0]
    merged = "L0003" if "L0001" in paused[0] else "L0001"
    assert f"as {merged} sees it" in (parallel / "method.md").read_text()
    assert lines.dirty(parallel) == []  # the failed merge was aborted
    assert not db.execute("SELECT * FROM paused").fetchall()  # the program goes on


def test_a_merge_that_breaks_main_is_undone(parallel, tmp_path, monkeypatch):
    """Both lines register E0001 on their own branches: each branch is valid,
    the two together aren't."""
    db = conn(tmp_path)
    look(parallel, db)
    monkeypatch.setenv("STAND_IN_MODE", "register")
    both_lines(parallel)
    notes = look(parallel, db)
    # Dec 2: the line whose merge was undone isn't stopped; its next run renumbers
    assert not any(n.startswith("paused L") for n in notes)
    assert any("next run fixes what keeps its work out of main" in n and "E0001" in n for n in notes)
    registered = (parallel / "ledger" / "experiments.jsonl").read_text().count('"E0001"')
    assert registered == 1
    assert check_program(config.load(parallel))[0] == []


def test_lines_get_ids_that_never_collide(parallel, tmp_path, monkeypatch):
    monkeypatch.setenv("ROBOROBO_IDS", str(tmp_path / "ids.db"))
    first = config.load(lines.worktree(config.load(parallel), "L0001").repo)
    second = config.load(lines.worktree(config.load(parallel), "L0003").repo)
    taken = [records.next_id(p, "E") for p in (first, second, first, second)]
    assert taken == ["E0001", "E0002", "E0003", "E0004"]


def test_a_worktree_renders_like_main(parallel):
    tree = lines.worktree(config.load(parallel), "L0001")
    assert tree.repo != parallel and tree.home == parallel.resolve()
    assert template_drift(tree) == []


def test_a_run_cannot_send_commands_for_another_lines_folder(parallel):
    one = lines.worktree(config.load(parallel), "L0001")
    other = lines.worktree(config.load(parallel), "L0003")
    server = service_api.serve("127.0.0.1", 0)
    url = f"http://127.0.0.1:{server.server_address[1]}"
    service_api.ACTIVE.add("token-one", one.repo)
    try:
        code, why = post(url, {"argv": ["jobs"], "repo": str(other.repo), "token": "token-one"})
        assert code == 403 and "isn't this run's folder" in why
        code, _ = post(url, {"argv": ["jobs"], "repo": str(one.repo), "token": "token-one"})
        assert code == 200
    finally:
        service_api.ACTIVE.remove("token-one")
        server.shutdown()


def test_a_long_run_holds_nothing_else_back(parallel, tmp_path, monkeypatch):
    """Chris, Nov 30: "so I need to let all runs finish before starting any new
    ones". A line starts while another runs; what is pushed meanwhile is
    merged; each run is merged as it ends; half-done work isn't touched."""
    db = conn(tmp_path)
    look(parallel, db)
    prog = config.load(parallel)
    gate = tmp_path / "gate"
    monkeypatch.setenv("STAND_IN_MODE", "gate")
    monkeypatch.setenv("STAND_IN_GATE", str(gate))

    def glance(**how):
        return service.look(db, config.load(parallel), wait=False, **how)

    def let_go(lid):
        (tmp_path / f"gate.{lid}").write_text("")
        service.IN_FLIGHT[("demo", lid)][1].result(timeout=60)

    instruct(parallel, "## L0001 Heater\n\n1. Is it the heater?\n")
    notes = glance()
    (running,) = runs(db)
    assert running["line"] == "L0001" and running["ended"] is None
    assert any(n.startswith("running: ") and "L0001" in n for n in notes)
    while not (parallel.parent / "demo.L0001" / "wip-L0001.txt").exists():
        pass  # the run has committed half its work on its branch

    instruct(parallel, "## L0001 Heater\n\n1. Is it the heater?\n\n## L0003 Fan\n\n1. Does the fan matter?\n")
    notes = glance()  # the second line starts while the first runs
    assert sorted(r["line"] for r in runs(db)) == ["L0001", "L0003"]
    assert not any("merged L0001" in n for n in notes)
    assert not (parallel / "wip-L0001.txt").exists()  # the half-done branch was left alone
    assert len([r for r in runs(db) if r["line"] == "L0001"]) == 1  # its new section waits

    let_go("L0003")
    notes = glance()  # the run that ended is merged; the other goes on
    assert any("ran " in n and "L0003" in n for n in notes)
    assert (parallel / "wip-L0003.txt").exists() and not (parallel / "wip-L0001.txt").exists()
    assert git(parallel, "rev-parse", "HEAD") == git(parallel, "rev-parse", "origin/main")
    assert [r["line"] for r in runs(db) if r["ended"] is None] == ["L0001"]

    notes = glance(start=False)  # an update is waiting: nothing new starts
    let_go("L0001")
    monkeypatch.setenv("STAND_IN_MODE", "note")
    notes = look(parallel, db)  # merged, and its changed section now runs, to the end
    assert (parallel / "wip-L0001.txt").exists()
    assert all(r["ended"] for r in runs(db)) and not service.IN_FLIGHT
    assert len([r for r in runs(db) if r["line"] == "L0001"]) == 2
    assert check_program(prog)[0] == []
    assert git(parallel, "rev-parse", "HEAD") == git(parallel, "rev-parse", "origin/main")


def test_a_full_house_says_so(served, tmp_path, monkeypatch):
    """One slot (the default here): the second line waits and the page says why."""
    db = conn(tmp_path)
    look(served, db)
    monkeypatch.setenv("STAND_IN_MODE", "gate")
    monkeypatch.setenv("STAND_IN_GATE", str(tmp_path / "gate"))
    instruct(served, "## L0001 Heater\n\n1. Is it the heater?\n\n## L0003 Fan\n\n1. Does the fan matter?\n")
    notes = service.look(db, config.load(served), wait=False)
    assert len(runs(db)) == 1
    notes = service.look(db, config.load(served), wait=False)
    assert len(runs(db)) == 1
    assert any(n.startswith("waiting: L0003 waits for a free slot: 1 line(s) may run at once") for n in notes)
    (tmp_path / "gate.L0001").write_text("")
    (tmp_path / "gate.L0003").write_text("")
    look(served, db)  # the first ends and is merged
    look(served, db)  # the second runs
    assert sorted(r["line"] for r in runs(db)) == ["L0001", "L0003"]
    assert all(r["ended"] for r in runs(db)) and not service.IN_FLIGHT


def test_a_run_may_correct_records_it_wrote_before_they_merge(parallel, tmp_path, monkeypatch):
    """Nov 30: L0013 wrote two decisions with a mistake, fixed them in a later
    commit of the same run, and was paused for rewriting the ledger. The
    records had never reached main. What main holds stays untouchable."""
    db = conn(tmp_path)
    look(parallel, db)
    monkeypatch.setenv("STAND_IN_MODE", "amend")
    instruct(parallel, "## L0001 Heater\n\n1. Is it the heater?\n")
    notes = look(parallel, db)
    assert not any("paused" in n for n in notes)
    (ran,) = runs(db)
    assert json.loads(ran["problems"]) == []
    ledger = (parallel / "ledger" / "lines.jsonl").read_text()
    assert "mistake, corrected" in ledger and "mistaek" not in ledger  # merged, as corrected
    assert check_program(config.load(parallel))[0] == []  # and main's own history holds

    monkeypatch.setenv("STAND_IN_MODE", "tamper")
    instruct(parallel, "## L0003 Fan\n\n1. Does the fan matter?\n")
    notes = look(parallel, db)
    tampered = runs(db)[-1]
    assert "record(s) that main already holds" in tampered["problems"]
    assert any(n.startswith("L0003's next run fixes") for n in notes)  # kept out of main
    assert "Radiator" not in (parallel / "ledger" / "lines.jsonl").read_text()


def test_a_branch_beside_a_lines_is_not_a_line(served, tmp_path):
    """Nov 30: a run left line/L0019-submitted-1b74491; the service tried to
    merge it as a line and crashed at every start."""
    db = conn(tmp_path)
    look(served, db)
    git(served, "branch", "line/L0001-submitted-1b74491")
    git(served, "checkout", "-q", "line/L0001-submitted-1b74491")
    (served / "sent.txt").write_text("the code a job was sent with\n")
    commit(served, "sent with a job")
    git(served, "checkout", "-q", "main")
    assert lines.unmerged(config.load(served)) == []
    notes = look(served, db)
    assert not any("paused" in n or "merged" in n for n in notes)



def test_a_line_is_held_to_the_ids_it_was_handed(parallel, tmp_path, monkeypatch):
    """Nov 30: L0019 took E0171 from the service and used E0172 by hand, the
    number just handed to L0020. An id a line wasn't handed fails its run's
    check, before it can reach main; one it was handed passes."""
    db = conn(tmp_path)
    look(parallel, db)
    ids = tmp_path / "state" / "service.db"
    monkeypatch.setenv("ROBOROBO_IDS", str(ids))
    monkeypatch.setenv("STAND_IN_MODE", "register")  # registers E0001 without asking
    assert records.reserve(ids, "demo", "E", 1, "demo.L0003") == 1  # E0001 is L0003's
    instruct(parallel, "## L0001 Heater\n\n1. Is it the heater?\n")
    notes = look(parallel, db)
    (ran,) = runs(db)
    assert "E0001 wasn't handed to this line by `program next-id E`" in ran["problems"]
    assert any(n.startswith("L0001's next run fixes") for n in notes)  # renumbers, not stops
    assert "E0001" not in (parallel / "ledger" / "experiments.jsonl").read_text()  # not on main

    instruct(parallel, "## L0001 Heater\n\n1. Is it the heater?\n\n## L0003 Fan\n\n1. Does the fan matter?\n")
    notes = look(parallel, db)  # L0003 registers the id it was handed
    fan = [r for r in runs(db) if r["line"] == "L0003"][-1]
    assert json.loads(fan["problems"]) == []
    assert "E0001" in (parallel / "ledger" / "experiments.jsonl").read_text()
    assert run("next-id", "E", "--count", "2", "--repo", parallel) == 0
    held = [row for row in __import__("sqlite3").connect(ids).execute(
        "SELECT number, holder FROM issued WHERE letter = 'E' ORDER BY number")]
    assert held == [(1, "demo.L0003"), (2, "demo"), (3, "demo")]


def test_a_settings_change_on_main_reaches_a_lines_next_run(parallel, tmp_path, monkeypatch):
    """Dec 2: five lines were stopped as "needs fixing" after Chris raised
    worker_minutes. Each run read its settings before main was merged into its
    branch, so it ran with the old limit and its check rendered the brief from
    the old settings, which no longer matched the files."""
    from roborobo import night
    db = conn(tmp_path)
    look(parallel, db)
    instruct(parallel, "## L0001 Heater\n\n1. Is it the heater?\n")
    look(parallel, db)  # the line's branch exists, with the old settings
    toml = parallel / "program.toml"
    toml.write_text(toml.read_text().replace("worker_minutes = 1", "worker_minutes = 2"))
    assert run("apply", "--yes", "--repo", parallel, "-m", "longer runs") == 0
    minutes = []
    real = night.run_agent
    monkeypatch.setattr(night, "run_agent", lambda program, prompt, m, log, role="agent", model=None:
                        (minutes.append((role, m)), real(program, prompt, m, log, role, model))[1])
    instruct(parallel, "## L0001 Heater\n\n1. And now?\n")
    notes = look(parallel, db)
    assert not any("paused" in n for n in notes), notes
    assert json.loads(runs(db)[-1]["problems"]) == []
    assert ("agent", 2.0) in minutes  # the run had the new limit


def test_a_line_stops_only_when_the_scientist_is_needed(parallel, tmp_path, monkeypatch):
    """Dec 2, Chris: "this process is still far far too brittle." A problem a
    line can fix goes to its next run; a second run in a row that can't fix it,
    or a change to the scientist's own files, stops the line, saying why."""
    db = conn(tmp_path)
    look(parallel, db)
    monkeypatch.setenv("STAND_IN_MODE", "tamper")  # changes a record main holds: fixable
    instruct(parallel, "## L0001 Heater\n\n1. Is it the heater?\n")
    notes = look(parallel, db)
    assert any(n.startswith("L0001's next run fixes") for n in notes)
    from roborobo import dashboard
    dashboard.write(tmp_path / "state", db, [config.load(parallel)], {"demo": notes}, {})
    page = (tmp_path / "state" / "dashboard" / "demo" / "lines" / "L0001.html").read_text()
    assert "Fixing its last run" in page and "out of main, until the next run fixes" in page
    notes = look(parallel, db)  # the next run tampers again: two in a row
    assert any(n.startswith("paused L0001: two runs in a row couldn't fix") for n in notes), notes

    monkeypatch.setenv("STAND_IN_MODE", "human")  # edits the scientist's own file: needs them
    instruct(parallel, "## L0001 Heater\n\n1. Is it the heater?\n\n## L0003 Fan\n\n1. Does the fan matter?\n")
    notes = look(parallel, db)
    assert any(n.startswith("paused L0003: it needs you:") and "approv" in n for n in notes)
