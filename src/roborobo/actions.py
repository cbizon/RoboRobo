"""What the scientist can do from the dashboard.

The dashboard is reachable by anything in the cluster, agent pods included,
so every action needs the dashboard token: a secret only the scientist and
the service hold (``ROBOROBO_DASHBOARD_TOKEN``). Without a token configured
there are no actions and the page is read-only.

Actions, each a commit on the program's main branch made under the
repository lock, then pushed:

- ``line-status``: make a line the agent proposed ``active`` or drop it;
  pause, close or reopen a line, with a comment kept as a note saying why;
- ``instruct``: add to a line's own instruction
  (``lines/<line>/instruction.md``); answering one of a run's questions is an
  instruction that quotes the question. Nothing starts yet, and nothing
  waits: it is kept in the service's database and filed at the next look;
- ``pin``: name something the line must always keep current and show (its
  current algorithm, its phase diagram); the line makes it at its next run;
  ``unpin`` takes it off;
- ``model``: run a line's worker on another model than the program's, or
  put it back;
- ``branch``: open a new line from an existing one, defined in the
  scientist's words (what it is for, what closes it, what it always shows),
  active at once, with its first instruction saved for Start;
- ``start``: the scientist has said everything; the line runs next, whatever
  its daily limit or gap. Until then the line's automatic runs wait too;
- ``resume``: let a paused program or line run again.

Records these write are marked ``by: human``. That is as strong as the
token: an approval of the scientist's files still needs the scientist's
signature (``program approve``), which is not available here.
"""

from __future__ import annotations

import hmac
import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from roborobo import config, lines
from roborobo.config import Program
from roborobo.gitutil import git
from roborobo.mapview import fold_lines
from roborobo.records import next_id, schema_errors

LINE = re.compile(r"L\d{4}")
MAX_TEXT = 20000  # a long instruction from a discussion is pasted in whole


# Set by an action so the service looks now instead of at its next poll.
WAKE = threading.Event()


class Refused(Exception):
    """An action that isn't allowed, with the reason to show."""


def token() -> str | None:
    return os.environ.get("ROBOROBO_DASHBOARD_TOKEN") or None


def allowed(given: str | None) -> bool:
    expected = token()
    return bool(expected and given) and hmac.compare_digest(expected.encode(), given.encode())


def find(repos: list[Path], name: str) -> Program:
    for repo in repos:
        program = config.load(repo)
        if program.name == name:
            return program
    raise Refused(f"{name!r} isn't a program this service runs")


def line_of(program: Program, lid: str) -> dict:
    if not LINE.fullmatch(lid or ""):
        raise Refused(f"{lid!r} isn't a line id")
    path = program.repo / "ledger" / "lines.jsonl"
    folded = fold_lines([json.loads(row) for row in path.read_text().splitlines() if row.strip()])
    if lid not in folded:
        raise Refused(f"{lid} isn't a line of {program.name}")
    return folded[lid]


def now(program: Program) -> datetime:
    return datetime.now(ZoneInfo(program.timezone)).replace(microsecond=0)


def commit(program: Program, paths: list[str], message: str) -> None:
    from roborobo import service
    git(program.repo, "add", "--", *paths)
    git(program.repo, "commit", "-q", "-m", message, "--", *paths)
    problem = service.sync(program)
    if problem:
        raise Refused(f"recorded, but not pushed: {problem}")


# What the scientist may make of a line, from each status.
MOVES = {"proposed": {"active", "dropped"}, "active": {"paused", "closed"},
         "paused": {"active", "closed"}, "closed": {"active"}, "dropped": {"active"}}
DONE = {"active": "made active", "dropped": "dropped", "paused": "paused", "closed": "closed"}


def line_status(program: Program, lid: str, status: str, comment: str = "",
                purpose: str = "") -> str:
    """Change a line's status: approve or drop a proposed line, pause, close or
    reopen one. Closing, pausing and dropping take a comment, kept as the
    scientist's note on the line, so the record says why. A proposed line
    becomes active only with a purpose: the agent's, or one given here."""
    line = line_of(program, lid)
    now_is = line.get("status", "active")
    if status not in MOVES.get(now_is, set()):
        can = " or ".join(sorted(MOVES.get(now_is, set()))) or "nothing"
        raise Refused(f"{lid} is {now_is}; from there it can be made {can}")
    comment = (comment or "").strip()
    if status in ("closed", "paused", "dropped") and now_is != "proposed" and not comment:
        raise Refused("say why, so the record has it")
    if len(comment) > MAX_TEXT:
        raise Refused(f"that is over {MAX_TEXT} characters")
    at = now(program)
    base = {"line_id": lid, "at": at.isoformat(), "by": "human", "night": at.date().isoformat()}
    purpose = (purpose or "").strip()
    if len(purpose) > MAX_TEXT:
        raise Refused(f"that is over {MAX_TEXT} characters")
    if now_is == "proposed" and status == "active" and not (purpose or line.get("purpose")):
        raise Refused(f"{lid} doesn't say what it is for yet. Write its purpose first: a line "
                      "starts with a clear definition")
    change = {"record": "update", **base, "status": status}
    if purpose and status == "active":
        change["purpose"] = purpose
    records = [change]
    if comment:
        records.append({"record": "note", **base,
                        "text": f"{DONE[status].capitalize()} by {program.scientist}: {comment}"})
    for record in records:
        errors = schema_errors(record, "line.schema.json")
        if errors:
            raise Refused("that doesn't fit a line record: " + "; ".join(errors))
    with (program.repo / "ledger" / "lines.jsonl").open("a") as ledger:
        for record in records:
            ledger.write(json.dumps(record) + "\n")
    commit(program, ["ledger/lines.jsonl"],
           f"{lid} {DONE[status]} by {program.scientist}, from the dashboard")
    return f"{lid} is {DONE[status]}." + (" Your comment is saved as a note on the line."
                                           if comment else "")


def instruct(state: Path, program: Program, lid: str, text: str, question: str = "") -> str:
    """Save an instruction or an answer for a line. It is kept in the
    service's database and shown on the page at once; the service writes it
    into ``lines/<line>/instruction.md`` at its next look (``file_said``).
    Saving must not wait on the repository: answering five questions meant
    five waits for whatever the service was doing with it."""
    from roborobo import service
    line_of(program, lid)
    text = (text or "").strip()
    if not text:
        raise Refused("nothing was written")
    if len(text) > MAX_TEXT or len(question) > MAX_TEXT:
        raise Refused(f"that is over {MAX_TEXT} characters; write it in the repository instead")
    conn = service.connect(state / "service.db")
    try:
        conn.execute("INSERT INTO said (program, line, at, question, text) VALUES (?, ?, ?, ?, ?)",
                     (program.name, lid, now(program).isoformat(), question.strip(), text))
        conn.commit()
    finally:
        conn.close()
    return (f"Saved for {lid}. Nothing starts yet: add more if you like, then press Start "
            f"on {lid} when it's ready to go.")


def file_said(conn, program: Program) -> int:
    """Write what the scientist said from the dashboard into each line's own
    instruction file and commit it (the caller holds the repository and
    pushes). Returns how many entries were filed."""
    rows = conn.execute("SELECT id, line, at, question, text FROM said WHERE program = ? AND "
                        "filed = 0 ORDER BY id", (program.name,)).fetchall()
    if not rows:
        return 0
    touched = []
    for row in rows:
        lid, at = row["line"], datetime.fromisoformat(row["at"])
        path = program.repo / "lines" / lid / "instruction.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = [f"## {at:%Y-%m-%d %H:%M:%S}, {program.scientist}, from the dashboard", ""]
        if row["question"]:
            entry += ["You asked:", "", *(f"> {part}" for part in row["question"].splitlines()), "",
                      "Answer:", ""]
        entry += [row["text"], ""]
        before = path.read_text().rstrip("\n") + "\n\n" if path.exists() else (
            f"# Instructions for {lid}\n\nNewest last. {program.scientist} writes this file.\n\n")
        path.write_text(before + "\n".join(entry))
        rel = path.relative_to(program.repo).as_posix()
        if rel not in touched:
            touched.append(rel)
    lids = ", ".join(sorted({row["line"] for row in rows}))
    git(program.repo, "add", "--", *touched)
    git(program.repo, "commit", "-q", "-m",
        f"{program.scientist} said {len(rows)} thing(s) to {lids}, from the dashboard", "--", *touched)
    conn.executemany("UPDATE said SET filed = 1 WHERE id = ?", [(row["id"],) for row in rows])
    conn.commit()
    return len(rows)


def pin(program: Program, lid: str, title: str, about: str, slug: str = "",
        removed: bool = False) -> str:
    """Pin something to a line, or (removed) take it off. The file itself is
    the line's to make: lines/<line>/pinned/<slug>.<ext>."""
    line = line_of(program, lid)
    title, about = (title or "").strip(), (about or "").strip()
    if removed:
        if slug not in line.get("pinned", {}):
            raise Refused(f"{lid} has nothing pinned as {slug!r}")
        item = {**line["pinned"][slug], "removed": True}
    else:
        if not title or not about:
            raise Refused("give it a title and say what it must show")
        if len(title) > 80 or len(about) > MAX_TEXT:
            raise Refused("that is too long")
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
        if not slug:
            raise Refused("the title needs some letters or digits")
        item = {"slug": slug, "title": title, "about": about}
    at = now(program)
    record = {"record": "update", "line_id": lid, "at": at.isoformat(), "by": "human",
              "night": at.date().isoformat(), "pinned": [item]}
    errors = schema_errors(record, "line.schema.json")
    if errors:
        raise Refused("that doesn't fit a line record: " + "; ".join(errors))
    with (program.repo / "ledger" / "lines.jsonl").open("a") as ledger:
        ledger.write(json.dumps(record) + "\n")
    did = "unpinned from" if removed else "pinned to"
    commit(program, ["ledger/lines.jsonl"],
           f"{item['title']!r} {did} {lid} by {program.scientist}, from the dashboard")
    if removed:
        return f"{item['title']!r} is no longer pinned to {lid}. Its file and history stay."
    return (f"{title!r} is pinned to {lid}. The line makes it at its next run and keeps it "
            f"current from then on; press Start on {lid} to run it now.")


def branch(program: Program, parent: str, name: str, purpose: str, closes_when: str,
           pin_title: str = "", pin_about: str = "") -> str:
    """Open a new line that branches from ``parent``, as the scientist defines
    it. It is the scientist's line and active from the start; its definition
    is also its first instruction, saved for Start."""
    line_of(program, parent)
    name, purpose, closes_when = (name or "").strip(), (purpose or "").strip(), (closes_when or "").strip()
    pin_title, pin_about = (pin_title or "").strip(), (pin_about or "").strip()
    if not (2 <= len(name) <= 40):
        raise Refused("give the line a short name (2 to 40 characters)")
    if not purpose or not closes_when:
        raise Refused("say what the line is for and what would close it: a line starts with a "
                      "clear definition")
    if pin_about and not pin_title:
        raise Refused("to pin something, give it a title")
    if pin_title and not pin_about:  # what it must show is then what the line is for
        pin_about = purpose
    if max(len(purpose), len(closes_when), len(pin_about)) > MAX_TEXT or len(pin_title) > 80:
        raise Refused("that is too long")
    at = now(program)
    lid = next_id(program, "L")
    record = {"record": "open", "line_id": lid, "at": at.isoformat(), "by": "human",
              "night": at.date().isoformat(), "name": name, "status": "active", "parent": parent,
              "question": purpose, "purpose": purpose, "closes_when": closes_when,
              "question_source": f"{program.scientist}, opening the line from the dashboard, "
                                 f"{at:%b %-d}"}
    if pin_title:
        slug = re.sub(r"[^a-z0-9]+", "-", pin_title.lower()).strip("-")
        if not slug:
            raise Refused("the pin's title needs some letters or digits")
        record["pinned"] = [{"slug": slug, "title": pin_title, "about": pin_about}]
    errors = schema_errors(record, "line.schema.json")
    if errors:
        raise Refused("that doesn't fit a line record: " + "; ".join(errors))
    with (program.repo / "ledger" / "lines.jsonl").open("a") as ledger:
        ledger.write(json.dumps(record) + "\n")
    path = program.repo / "lines" / lid / "instruction.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"# Instructions for {lid}\n\nNewest last. {program.scientist} writes this file.\n\n"
        f"## {at:%Y-%m-%d %H:%M:%S}, {program.scientist}, from the dashboard\n\n"
        f"This is a new line, {name}, branching from {parent}. Read {parent}'s progress notes "
        f"and latest summary for where it starts from.\n\nWhat it is for: {purpose}\n\n"
        f"It closes when: {closes_when}\n\n"
        + (f"Always keep current and show: {pin_title} ({pin_about})\n\n" if pin_title else "")
        + "For this first run: write the line's progress notes, say in the summary how you "
          "read the definition above and what you will do first, and begin.\n")
    commit(program, ["ledger/lines.jsonl", path.relative_to(program.repo).as_posix()],
           f"{program.scientist} opened {lid} {name}, branching from {parent}, from the dashboard")
    return (f"{lid} {name} is open, branching from {parent}. This is its page: add anything "
            f"else you want it to know, then press Start for its first run.")


MODEL = re.compile(r"[a-z0-9][a-z0-9.-]{2,60}")


def set_model(program: Program, lid: str, model: str) -> str:
    """Set the model a line's worker runs on (empty: the program's again)."""
    line = line_of(program, lid)
    model = (model or "").strip()
    if model and not MODEL.fullmatch(model):
        raise Refused(f"{model!r} isn't a model id (for example claude-fable-5-2)")
    if model == (line.get("model") or ""):
        raise Refused(f"{lid} is already on {model or 'the program model'}")
    at = now(program)
    record = {"record": "update", "line_id": lid, "at": at.isoformat(), "by": "human",
              "night": at.date().isoformat(), "model": model}
    errors = schema_errors(record, "line.schema.json")
    if errors:
        raise Refused("that doesn't fit a line record: " + "; ".join(errors))
    with (program.repo / "ledger" / "lines.jsonl").open("a") as ledger:
        ledger.write(json.dumps(record) + "\n")
    commit(program, ["ledger/lines.jsonl"],
           f"{lid} set to run on {model or 'the program model'} by {program.scientist}, from the dashboard")
    return (f"{lid}'s worker runs on {model} from its next run. Its checker keeps the "
            "program's model." if model else f"{lid} is back on the program's model.")


def start(state: Path, program: Program, lid: str) -> str:
    """Start: everything the scientist wants to say to the line is said."""
    from roborobo import service
    line = line_of(program, lid)
    if line.get("status", "active") != "active":
        raise Refused(f"{lid} is {line.get('status')}; make it active first")
    # Take in what was pushed (an instruction written in a discussion, pushed a
    # moment before Start): Start covers everything said before it. On Dec 2 a
    # Start overtook the push, the run went without the instruction, and the
    # instruction waited for another Start that nobody knew was needed.
    with lines.MERGE_LOCK:
        problem = service.sync(program)
    if problem:
        raise Refused(f"couldn't take in what was pushed, so nothing started: {problem}")
    conn = service.connect(state / "service.db")
    try:
        # Pick up an instruction pushed since the last look, so Start covers it.
        for line_id, key, detail in service.line_instruction_events(program):
            if line_id == lid:
                service.add_event(conn, program, lid, "instruction", key, detail, "held")
        released = service.start_line(conn, program, lid)
        released += conn.execute("SELECT COUNT(*) FROM said WHERE program = ? AND line = ? AND "
                                 "filed = 0", (program.name, lid)).fetchone()[0]
    finally:
        conn.close()
    what = (f"with your {released} new instruction{'s' if released != 1 else ''}" if released
            else "from its progress notes (no new instruction)")
    conn = service.connect(state / "service.db")
    try:
        running = conn.execute("SELECT stem FROM runs WHERE program = ? AND line = ? AND ended IS "
                               "NULL ORDER BY id DESC", (program.name, lid)).fetchone()
    finally:
        conn.close()
    if running:
        return (f"{lid} is running now ({running['stem']}). It runs again as soon as that run "
                f"ends, {what}.")
    return f"{lid} starts within a minute, {what}."


def resume(state: Path, program: Program, lid: str = "") -> str:
    from roborobo import service
    if lid:
        line_of(program, lid)
    name = f"{program.name}:{lid}" if lid else program.name
    conn = service.connect(state / "service.db")
    try:
        if not service.resume(conn, name):
            raise Refused(f"{name} isn't paused")
    finally:
        conn.close()
    return f"{name} is resumed and will run again within a minute."


def perform(state: Path, repos: list[Path], form: dict[str, str]) -> str:
    """Carry out one action from the dashboard's form. Raises Refused with the
    reason if it isn't allowed."""
    if not token():
        raise Refused("this dashboard is read-only: no dashboard token is configured")
    if not allowed(form.get("token")):
        raise Refused("that isn't the dashboard token")
    program = find(repos, form.get("program", ""))
    action = form.get("action")
    # Saying something, Start and Resume touch only the service's database, so
    # they never wait for whatever the service is doing with the repository.
    if action == "instruct":
        return instruct(state, program, form.get("line", ""), form.get("text", ""),
                        form.get("question", ""))  # and no look: nothing runs until Start
    if action in ("start", "resume"):
        said = start(state, program, form.get("line", "")) if action == "start" else \
            resume(state, program, form.get("line", ""))
        WAKE.set()
        return said
    with lines.MERGE_LOCK:  # the service's own commits, merges and pushes wait, and so do we
        if action == "line-status":
            said = line_status(program, form.get("line", ""), form.get("status", ""),
                               form.get("comment", ""), form.get("purpose", ""))
        elif action == "pin":
            said = pin(program, form.get("line", ""), form.get("title", ""), form.get("about", ""))
        elif action == "unpin":
            said = pin(program, form.get("line", ""), "", "", form.get("slug", ""), removed=True)
        elif action == "model":
            said = set_model(program, form.get("line", ""), form.get("model", ""))
        elif action == "branch":
            said = branch(program, form.get("line", ""), form.get("name", ""),
                          form.get("purpose", ""), form.get("closes_when", ""),
                          form.get("pin_title", ""), form.get("pin_about", ""))
        else:
            raise Refused(f"{action!r} isn't something this page can do")
    WAKE.set()
    return said
