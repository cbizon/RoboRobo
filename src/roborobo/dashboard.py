"""The service's dashboard: every line's state, then each line's own page.

``program serve`` writes ``<state>/dashboard/index.html`` after every look,
and each program's map beside it (``<state>/dashboard/<program>/map.html``),
and serves the folder over HTTP. The pages are built from the records and
the service's database; no prose is written here.

The home page is a list and nothing is answered on it: per program, anything
wrong with the program as a whole (paused, failed jobs); then who is in
which state (stopped, waiting on the scientist, running, queued, idle),
each a link to its row; then every line once, each followed by its
branches indented under it, so a line that gathers others' results shows
as their parent. Paused, closed and dropped lines are behind a toggle.
Each row says what the line is for and what happens next. A line's page
names its parent under the title and lists its branches, with each one's
state, near the top.

Each line has a page (``<program>/lines/<line>.html``) meant to be read top
to bottom: its state in a sentence; what it is for (the agent's ``purpose``,
then the scientist's own words); where it stands; its pinned items (what it
always keeps current: an algorithm, a diagram), each with its earlier
versions a click away; its latest run, with the
checker's view of it or why it wasn't checked; the scientist's turn (each
question of that run with its context, collapsing to the answer once
answered, and a box for anything else); earlier runs. A bar fixed to the
foot of the window says what is saved and holds Start, the only thing that
runs the line. Documents, notes, pause and close are folded under More.

Every experiment, decision and data folder has a page too
(``<program>/experiments|decisions|artifacts/<id>.html``), and its id links
there wherever it is written, in records and in rendered documents alike,
with what it is on hover.

Every document a line keeps (files in ``lines/<line>/``, files its records
point to, its runs' summaries and reviews) gets a page of its own
(``<program>/docs/<path>.html``): Markdown rendered, JSON laid out, anything
else as text.
"""

from __future__ import annotations

import copy
import hashlib
import html
import json
import re
import sqlite3
import threading
from datetime import datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from zoneinfo import ZoneInfo

import markdown

from roborobo import actions, artifacts, cluster, mapview, pull
from roborobo.config import Program
from roborobo.gitutil import file_history, show
from roborobo.mapview import fold_lines
from roborobo.night import with_model
from roborobo.records import documents, load_ledger

STYLE = """
:root { --bg:#f3f6f8; --surface:#fff; --fg:#16212b; --muted:#586674; --line:#d3dbe2;
  --accent:#1d5f8a; --good:#2b7a58; --warn:#a86a12; --bad:#b03f38;
  font-family: "IBM Plex Sans", system-ui, -apple-system, "Segoe UI", sans-serif; }
@media (prefers-color-scheme: dark) { :root { --bg:#10151a; --surface:#182029; --fg:#e3e9ee;
  --muted:#9aa8b5; --line:#2d3945; --accent:#74b6e0; --good:#5fc59a; --warn:#e2ad52;
  --bad:#e88077; color-scheme: dark; } }
body { background: var(--bg); color: var(--fg); margin: 0 auto; max-width: 1100px;
  padding: 16px; line-height: 1.45; }
h1 { font-size: 1.4rem; margin: 0 0 4px; } h2 { font-size: 1.15rem; margin: 28px 0 8px; }
h3 { font-size: .95rem; margin: 18px 0 6px; color: var(--muted); text-transform: uppercase;
  letter-spacing: .04em; }
.meta { color: var(--muted); font-size: .9rem; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: 8px;
  padding: 10px 14px; margin: 6px 0; }
.needs .card { border-left: 4px solid var(--warn); }
.needs .bad { border-left-color: var(--bad); }
table { width: 100%; border-collapse: collapse; background: var(--surface);
  border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
th, td { text-align: left; vertical-align: top; padding: 8px 10px;
  border-bottom: 1px solid var(--line); font-size: .92rem; }
th { color: var(--muted); font-weight: 500; }
code { font-family: "IBM Plex Mono", ui-monospace, Menlo, monospace; font-size: .85em; }
a { color: var(--accent); }
.good { color: var(--good); } .warn { color: var(--warn); } .bad { color: var(--bad); }
.none { color: var(--muted); }
form.act { display: inline-block; margin: 6px 8px 0 0; }
form.act.wide { display: block; margin-right: 0; }
form.act select { font: inherit; margin-right: 8px; padding: 4px; }
form.act textarea { display: block; box-sizing: border-box; width: 100%; min-height: 80px;
  margin-bottom: 4px; font: inherit; }
.said { background: var(--good); color: var(--surface); border-radius: 8px; padding: 10px 14px;
  margin-bottom: 12px; }
.status { color: var(--muted); font-size: .8rem; text-transform: uppercase; letter-spacing: .04em; }
tr.inactive td { opacity: .75; }
.state { display: inline-block; border-radius: 10px; padding: 1px 9px; font-size: .8rem;
  font-weight: 600; color: #fff; background: var(--muted); white-space: nowrap; }
.state-running { background: var(--good); } .state-you { background: var(--warn); }
.state-stuck { background: var(--bad); } .state-queued, .state-jobs { background: var(--accent); }
.state-idle, .state-closed, .state-paused, .state-dropped, .state-proposed { background: var(--muted); }
a.term { color: inherit; text-decoration: underline dotted; cursor: help; }
a.exp, a.dec, a.art { white-space: nowrap; }
.ahead { margin-top: 6px; font-size: .88rem; }
form.act button { font: inherit; font-weight: 600; padding: 5px 14px; border-radius: 6px;
  border: 1px solid var(--accent); background: var(--accent); color: #fff; cursor: pointer;
  box-shadow: 0 1px 2px rgba(0, 0, 0, .25); }
form.act button:hover { filter: brightness(1.12); }
form.act button:active { box-shadow: none; transform: translateY(1px); }
.token-row { display: block; margin: 6px 0; font-size: .9rem; color: var(--warn); }
.token-row input { font: inherit; width: 22em; max-width: 100%; }
form.act button:disabled { opacity: .6; cursor: default; }
.new { background: var(--accent); color: var(--surface); border-radius: 4px; padding: 0 5px;
  font-size: .75rem; margin-left: 4px; }
details summary { cursor: pointer; } details[open] summary { color: var(--muted); }
div.doc { background: var(--surface); border: 1px solid var(--line); border-radius: 8px;
  padding: 4px 18px; overflow-x: auto; }
div.doc table { width: auto; } pre { white-space: pre-wrap; word-break: break-word; }
.pinbox { max-height: 520px; overflow: auto; border-top: 1px solid var(--line); margin-top: 8px;
  padding-top: 4px; }
.pin-img { max-width: 100%; height: auto; display: block; }
.pin-nav { font-size: 1.05rem; } .pin-nav b { margin: 0 14px; }
form.act input[name=title], form.act input[name=name], form.act input[name=pin_title] { display: block; box-sizing: border-box; width: 100%; font: inherit;
  margin-bottom: 4px; padding: 4px 6px; }
.said { position: sticky; top: 8px; z-index: 2; box-shadow: 0 2px 6px rgba(0, 0, 0, .25); }
.row { background: var(--surface); border: 1px solid var(--line); border-radius: 8px;
  padding: 10px 14px; margin: 6px 0; }
.tally p { margin: 3px 0; } .tally a { white-space: nowrap; }
.row:target { outline: 2px solid var(--accent); }
.row-head a { text-decoration: none; font-size: 1.02rem; } .row-head .state { margin-left: 6px; }
.row-now { font-weight: 600; margin-top: 2px; } .row-what { margin-top: 4px; }
.row-facts { margin-top: 4px; }
.row.inactive { opacity: .8; }
.now { font-size: 1.05rem; font-weight: 600; }
blockquote { margin: 8px 0; padding: 4px 14px; border-left: 3px solid var(--line); }
.who { color: var(--muted); font-size: .8rem; text-transform: uppercase; letter-spacing: .04em;
  margin: 14px 0 4px; }
ul.stands { padding-left: 22px; margin: 6px 0; } ul.stands li { margin: 5px 0; }
ul.stands li.changed { list-style: none; margin-left: -22px; padding: 3px 8px 3px 6px;
  border-left: 4px solid var(--accent); background: color-mix(in srgb, var(--accent) 9%, transparent);
  border-radius: 0 6px 6px 0; }
ul.stands .new { margin: 0 6px 0 0; }
.reply { border-left: 3px solid var(--line); padding: 2px 12px; margin: 8px 0; }
.finding { border-left-color: var(--bad); } .finding p { margin: 4px 0; }
.turn { border-left: 4px solid var(--warn); } .turn.done { border-left-color: var(--good); }
.answered { margin: 8px 0 2px; white-space: pre-wrap; }
details.card > summary { color: var(--fg); }
details.more { margin-top: 28px; } details.more > summary { font-weight: 600; }
body { padding-bottom: 90px; }
.bar { position: fixed; left: 0; right: 0; bottom: 0; background: var(--surface);
  border-top: 2px solid var(--accent); box-shadow: 0 -2px 8px rgba(0, 0, 0, .15); }
.bar-in { max-width: 1100px; margin: 0 auto; padding: 10px 16px; display: flex; gap: 14px;
  align-items: center; justify-content: space-between; font-weight: 600; }
.bar form.act { margin: 0; flex: none; }
"""
QUIET_DAYS = 3        # an active line not heard from in longer is marked
MAX_DOC_BYTES = 2_000_000


def esc(text) -> str:
    return html.escape(str(text))


def signature(line: dict, summary: str | None, review: str | None) -> str:
    """Changes whenever a line has something new to read: its state, its
    latest summary or review, or a note."""
    seen = json.dumps([line.get("state"), line.get("status"), summary, review,
                       len(line.get("notes", []))])
    return hashlib.sha256(seen.encode()).hexdigest()[:16]


# Marks lines changed since their page was last opened in this browser. What
# was seen is kept in the browser only (localStorage); without it, nothing is
# marked and the page reads the same.
MARK_NEW = """<script>
document.querySelectorAll(".show-inactive").forEach(function (box) {
  var rows = box.closest("label").nextElementSibling.querySelectorAll(".row.inactive");
  function apply() { rows.forEach(function (row) { row.hidden = !box.checked; }); }
  try { box.checked = localStorage.getItem("roborobo:show-inactive") === "1"; } catch (e) {}
  apply();
  box.addEventListener("change", function () {
    try { localStorage.setItem("roborobo:show-inactive", box.checked ? "1" : "0"); } catch (e) {}
    apply();
  });
});
try {
  document.querySelectorAll(".row[data-line]").forEach(function (row) {
    if (!row.classList.contains("inactive") &&
        localStorage.getItem("roborobo:" + row.dataset.line) !== row.dataset.sig) {
      row.querySelector(".new").hidden = false;
    }
  });
} catch (e) {}
</script>"""


def mark_seen(key: str, sig: str) -> str:
    return ("<script>try { localStorage.setItem(" + json.dumps("roborobo:" + key) + ", "
            + json.dumps(sig) + "); } catch (e) {}</script>")


def form(program: Program, action: str, button: str, line: str = "", fields: str = "",
         **hidden: str) -> str:
    """A form for one dashboard action, or nothing when the page is read-only
    (no dashboard token configured). The token is filled in by the page's
    script from the browser, never written into the page."""
    if not actions.token():
        return ""
    values = {"action": action, "program": program.name, "line": line, "token": "", **hidden}
    inputs = "".join(f"<input type=hidden name={esc(k)} value='{esc(v)}'>"
                     for k, v in values.items())
    kind = "act wide" if fields else "act"
    return (f"<form class='{kind}' method=post action='/action'>{inputs}{fields}"
            f"<button>{esc(button)}</button></form>")


# Fills the token into a form when it is sent. The token is asked for once and
# kept in this browser; "forget" removes it.
ACT = """<script>
// The token is asked for in the page itself (a browser may silently block a
// pop-up question, and then the button would do nothing).
// One listener for the page, so a form put there later (the bar is redrawn
// as the line's state changes) works like the rest.
document.addEventListener("submit", function (e) {
  var f = e.target;
  if (!f.matches || !f.matches("form.act")) return;
  (function () {
    var t = null, button = f.querySelector("button");
    try { t = localStorage.getItem("roborobo:token"); } catch (x) {}
    var ask = f.querySelector("input.token-ask");
    if (ask && ask.value.trim()) {
      t = ask.value.trim();
      try { localStorage.setItem("roborobo:token", t); } catch (x) {}
    }
    if (!t) {
      e.preventDefault();
      if (!ask) {
        var row = document.createElement("label");
        row.className = "token-row";
        row.textContent = "Your dashboard token, once for this browser: ";
        ask = document.createElement("input");
        ask.type = "password"; ask.className = "token-ask"; ask.autocomplete = "off";
        row.appendChild(ask);
        f.insertBefore(row, button);
      }
      ask.focus();
      return;
    }
    f.querySelector("[name=token]").value = t;
    button.textContent = "Sending…";
    setTimeout(function () { button.disabled = true; }, 0);
  })();
});
</script>"""

# A line's page is left open while its line starts and ends runs. Its state
# and its bar follow along, without touching what is being typed.
LIVE = """<script>
setInterval(function () {
  fetch(location.pathname, {cache: "no-store"}).then(function (r) { return r.text(); })
    .then(function (text) {
      var fresh = new DOMParser().parseFromString(text, "text/html");
      [".now", ".bar"].forEach(function (which) {
        var mine = document.querySelector(which), theirs = fresh.querySelector(which);
        if (mine && theirs && mine.innerHTML !== theirs.innerHTML &&
            !mine.contains(document.activeElement)) mine.innerHTML = theirs.innerHTML;
      });
    }).catch(function () {});
}, 20000);
</script>"""


class Marks:
    """Turns record text into HTML that links what it mentions: a term (or an
    alias) to its definition, shown on hover; a line's id or name to the
    line's page; a document's path or file name to its page; an experiment,
    decision or data id (E0131, D0106, A0232) to its page, with what it is on
    hover. An id nobody can follow is noise."""

    def __init__(self, program: Program, lines: dict[str, dict], terms: list[dict],
                 base: str, records: dict | None = None):
        self.base = base
        self.ids = record_ids(records or {})
        self.experiment_lines = {eid: entry["registration"].get("line_id") for eid, entry in
                                 fold_experiments(records or {}).items()}
        # lowercased text -> kind, href, title, and the exact spelling if only that counts
        self.targets: dict[str, tuple[str, str, str, str | None]] = {}

        def add(text: str, kind: str, href: str, title: str = "", exact: bool = False) -> None:
            self.targets.setdefault(text.lower(), (kind, href, title, text if exact else None))

        for lid, line in lines.items():
            add(lid, "line", f"lines/{lid}.html", line.get("name", ""))
            for rel, _ in line_documents(program, lid, line):
                if is_repo_file(program, rel):
                    add(rel, "doc", f"docs/{rel}.html")
                    add(Path(rel).name, "doc", f"docs/{rel}.html", rel)
        for term in terms:
            for name in [term["term"], *term.get("aliases", [])]:
                add(name, "term", f"terms.html#{term['term_id']}", term["definition"])
        for lid, line in lines.items():  # a line's name, unless a term has it
            name = line.get("name", "")
            if len(name) >= 6:  # as written only: "Heater" the line, not every heater
                add(name, "line", f"lines/{lid}.html", f"line {lid}", exact=True)
        names = sorted(self.targets, key=len, reverse=True)
        self.pattern = re.compile(
            r"(?<![\w/.-])(" + "|".join([re.escape(n) for n in names] + [r"[EDAT]\d{4}"])
            + r")(?![\w/-]|\.\w)", re.IGNORECASE)

    def at(self, base: str) -> "Marks":
        """The same links, for a page somewhere else."""
        other = copy.copy(self)
        other.base = base
        return other

    def __call__(self, text) -> str:
        text = str(text or "")
        out, at = [], 0
        for found in self.pattern.finditer(text):
            if found[1].lower() in self.targets:
                kind, href, title, exact = self.targets[found[1].lower()]
            elif found[1] in self.ids:
                (kind, href, title), exact = self.ids[found[1]], None
            else:
                continue
            if exact and found[1] != exact:
                continue
            out.append(esc(text[at:found.start()]))
            out.append(f"<a class={kind} href='{esc(self.base + href)}'"
                       + (f" title='{esc(title)}'" if title else "") + f">{esc(found[1])}</a>")
            at = found.end()
        out.append(esc(text[at:]))
        return "".join(out)


def fold_experiments(records: dict) -> dict[str, dict]:
    """Each experiment: its latest registration, with its outcome if it has one."""
    found: dict[str, dict] = {}
    for record in records.get("experiments.jsonl", []):
        entry = found.setdefault(record["experiment_id"], {"registration": {}, "outcome": None})
        if record["record"] == "registration":
            entry["registration"] = record
        else:
            entry["outcome"] = record
    return found


def record_ids(records: dict) -> dict[str, tuple[str, str, str]]:
    """Every experiment, decision and data id: (kind, page, what it is in a line)."""
    ids = {}
    for eid, entry in fold_experiments(records).items():
        reg, outcome = entry["registration"], entry["outcome"]
        what = reg.get("title") or mapview.short(reg.get("hypothesis", ""), 140)
        ids[eid] = ("exp", f"experiments/{eid}.html",
                    f"Experiment: {what} ({outcome['status'] if outcome else 'no outcome yet'})")
    for record in records.get("decisions.jsonl", []):
        ids[record["decision_id"]] = (
            "dec", f"decisions/{record['decision_id']}.html",
            f"Decision ({record['status']}): {mapview.short(record['decision'], 220)}")
    for term in records.get("terms.jsonl", []):  # a term cited by its id
        ids[term["term_id"]] = ("term", f"terms.html#{term['term_id']}",
                                f"{term['term']}: {term['definition']}")
    for aid, item in artifacts.fold(records.get("artifacts.jsonl", [])).items():
        gone = ", deleted" if item.get("deleted") else ""
        ids[aid] = ("art", f"artifacts/{aid}.html",
                    f"Data: {item.get('files', '?')} files on {item.get('host', '?')}"
                    + (f", from {item['experiment_id']}" if item.get("experiment_id") else "") + gone)
    return ids


def link_html(rendered: str, m: "Marks") -> str:
    """Rendered HTML with what its text mentions linked, as in the records.
    Text already inside a link or a code block is left alone."""
    out, inside = [], 0
    for part in re.split(r"(<[^>]+>)", rendered):
        if part.startswith("<"):
            if re.match(r"<(a|pre)\b", part):
                inside += 1
            elif re.match(r"</(a|pre)>", part):
                inside -= 1
            out.append(part)
        else:
            out.append(m(html.unescape(part)) if part.strip() and not inside else part)
    return "".join(out)


def prose(text, m: "Marks") -> str:
    """Record text as paragraphs: a line break in the record is a break on
    the page, so a long account doesn't run together."""
    parts = [part.strip() for part in str(text or "").splitlines() if part.strip()]
    return "".join(f"<p>{m(part)}</p>" for part in parts)


def statements(text: str) -> list[str]:
    """A line's state as separate statements: its own lines if it was written
    as a list, else its sentences."""
    rows = [re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", row).strip() for row in str(text or "").splitlines()]
    rows = [row for row in rows if row]
    if len(rows) > 1:
        return rows
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+(?=[A-Z(\[])", " ".join(rows))
            if part.strip()]


SAME_RUN = 20 * 60  # state records this close together are one run's


def state_before(line: dict) -> str | None:
    """The line's state before its latest run wrote the current one: the
    newest earlier state record that isn't part of the same run. None if the
    line has only ever had one state."""
    states = line.get("states", [])
    if len(states) < 2:
        return None
    latest = datetime.fromisoformat(states[-1][0].replace("Z", "+00:00")).timestamp()
    for at, text in reversed(states[:-1]):
        if latest - datetime.fromisoformat(at.replace("Z", "+00:00")).timestamp() > SAME_RUN:
            return text
    return None


def state_list(line: dict, m: "Marks") -> str:
    """Where a line stands, as a list, with what its latest run added or
    changed marked."""
    now = statements(line.get("state", ""))
    if not now:
        return "<p class=none>not recorded</p>"
    same = lambda text: " ".join(text.split()).rstrip(".").lower()  # noqa: E731
    before = state_before(line)
    old = {same(part) for part in statements(before)} if before is not None else None
    items = []
    for part in now:
        changed = old is not None and same(part) not in old
        items.append(f"<li class=changed><span class=new>new</span> {m(part)}</li>" if changed
                     else f"<li>{m(part)}</li>")
    note = ""
    if old is not None:
        count = sum("class=changed" in item for item in items)
        when_said = local_date(line["states"][-1][0])
        note = (f"<p class=meta>{plural(count, 'statement')} new or changed in the latest "
                f"update ({esc(when_said)}), marked.</p>" if count else
                f"<p class=meta>Nothing changed in the latest update ({esc(when_said)}).</p>")
    return f"<ul class=stands>{''.join(items)}</ul>{note}"


def local_date(iso: str) -> str:
    return f"{datetime.fromisoformat(iso.replace('Z', '+00:00')):%b %-d}"


def show_value(value, m: "Marks") -> str:
    if isinstance(value, list):
        return "<ul>" + "".join(f"<li>{show_value(item, m)}</li>" for item in value) + "</ul>"
    if isinstance(value, dict):
        return "<ul>" + "".join(f"<li><b>{esc(key)}:</b> {show_value(item, m)}</li>"
                                for key, item in value.items()) + "</ul>"
    return m(value)


OUTCOME_KIND = {"supported": "good", "falsified": "bad", "inconclusive": "warn", "abandoned": "none"}


def experiment_page(program: Program, eid: str, entry: dict, records: dict, m: "Marks") -> str:
    reg, outcome = entry["registration"], entry["outcome"]
    status = outcome["status"] if outcome else "no outcome yet"
    out = [f"<p class=meta><a href='../../index.html'>← all lines</a></p>",
           f"<h1>{esc(eid)} · {esc(reg.get('title') or 'Experiment')}</h1>",
           f"<p class=now><span class={OUTCOME_KIND.get(status, 'none')}>{esc(status.capitalize())}"
           "</span></p>",
           "<p class=meta>" + " · ".join(filter(None, [
               f"line {m(reg['line_id'])}" if reg.get("line_id") else "",
               esc(reg.get("rq_id", "")), f"registered {esc(local(program, reg.get('at')))}"
               if reg.get("at") else "", f"runs on {esc(reg['host'])}" if reg.get("host") else "",
               f"replaces {m(reg['supersedes'])}" if reg.get("supersedes") else ""])) + "</p>"]
    for label, key in (("What it expected", "hypothesis"), ("What it did", "method"),
                       ("How it was judged", "judged_by"), ("It would be wrong if", "falsified_if")):
        if reg.get(key):
            out += [f"<h3>{label}</h3>", prose(reg[key], m)]
    out.append("<h3>What happened</h3>")
    if outcome:
        out.append(prose(outcome.get("result", ""), m))
        for label, key in (("Evidence", "evidence"), ("What it cost", "cost_actual")):
            if outcome.get(key):
                out += [f"<h3>{label}</h3>", show_value(outcome[key], m)]
    else:
        out.append("<p class=none>No outcome is recorded yet.</p>")
    data = [aid for aid, item in artifacts.fold(records.get("artifacts.jsonl", [])).items()
            if item.get("experiment_id") == eid]
    if data:
        out += ["<h3>Data it produced</h3>", "<p>" + ", ".join(m(aid) for aid in data) + "</p>"]
    about = [r["decision_id"] for r in records.get("decisions.jsonl", [])
             if eid in r.get("affects", [])]
    if about:
        out += ["<h3>Decisions about it</h3>", "<ul>" + "".join(
            f"<li>{m(did)}: {esc(m.ids[did][2])}</li>" for did in dict.fromkeys(about)) + "</ul>"]
    return page(f"{eid} · {reg.get('title', '')}", "\n".join(out))


def decision_page(program: Program, record: dict, m: "Marks") -> str:
    did = record["decision_id"]
    out = ["<p class=meta><a href='../../index.html'>← all lines</a></p>",
           f"<h1>{esc(did)} · a decision, {esc(record['status'])}</h1>",
           f"<p class=meta>by {esc(record['by'])}, {esc(local(program, record['at']))}</p>",
           prose(record["decision"], m)]
    for label, key in (("Why", "rationale"), ("What else was possible", "alternatives"),
                       ("What it affects", "affects"), ("Replaces", "supersedes")):
        if record.get(key):
            out += [f"<h3>{label}</h3>", show_value(record[key], m)]
    return page(did, "\n".join(out))


def artifact_page(program: Program, aid: str, item: dict, m: "Marks") -> str:
    out = ["<p class=meta><a href='../../index.html'>← all lines</a></p>",
           f"<h1>{esc(aid)} · data</h1>",
           f"<p>{esc(item.get('files', '?'))} files, {esc(item.get('bytes', '?'))} bytes, on "
           f"<b>{esc(item.get('host', '?'))}</b> at <code>{esc(item.get('path', '?'))}</code>"
           + (" <span class=bad>(deleted)</span>" if item.get("deleted") else "") + "</p>"]
    shown = {key: item[key] for key in ("experiment_id", "line_id", "provenance", "job", "code",
                                        "inputs", "manifest", "note", "reason") if item.get(key)}
    out.append(show_value(shown, m))
    return page(aid, "\n".join(out))


def write_record_pages(base: Path, program: Program, records: dict, m: "Marks") -> None:
    """A page per experiment, decision and data folder, so every id mentioned
    anywhere leads somewhere."""
    here = m.at("../")
    for name in ("experiments", "decisions", "artifacts"):
        (base / name).mkdir(parents=True, exist_ok=True)
    for eid, entry in fold_experiments(records).items():
        (base / "experiments" / f"{eid}.html").write_text(
            experiment_page(program, eid, entry, records, here))
    latest = {r["decision_id"]: r for r in records.get("decisions.jsonl", [])}
    for did, record in latest.items():
        (base / "decisions" / f"{did}.html").write_text(decision_page(program, record, here))
    for aid, item in artifacts.fold(records.get("artifacts.jsonl", [])).items():
        (base / "artifacts" / f"{aid}.html").write_text(artifact_page(program, aid, item, here))


def program_terms(records: dict) -> list[dict]:
    """The program's terms, the latest definition of each, by name."""
    latest: dict[str, dict] = {}
    for record in records.get("terms.jsonl", []):
        latest[record["term_id"]] = record
    return sorted(latest.values(), key=lambda t: t["term"].lower())


def terms_page(program: Program, terms: list[dict], m: Marks) -> str:
    out = ["<p class=meta><a href='../index.html'>← all lines</a></p>",
           f"<h1>Terms used in {esc(program.name)}</h1>",
           "<p class=meta>The names the records use, as the program defines them "
           "(ledger/terms.jsonl). On every page, a dotted underline marks a term; hover for its "
           "definition.</p>"]
    for term in terms:
        also = (f" <span class=meta>also: {esc(', '.join(term['aliases']))}</span>"
                if term.get("aliases") else "")
        out.append(f"<div class=card id='{esc(term['term_id'])}'><b>{esc(term['term'])}</b>{also}"
                   f"<br>{esc(term['definition'])}</div>")
    if not terms:
        out.append("<p class=none>None defined yet.</p>")
    return page(f"Terms · {program.name}", "\n".join(out))


def related(lines: dict[str, dict], lid: str, base: str) -> str:
    """Links to the lines this one came from, branches into and feeds."""
    def link(other: str) -> str:
        name = lines.get(other, {}).get("name", "")
        return f"<a class=line href='{esc(base)}lines/{esc(other)}.html'>{esc(other)} {esc(name)}</a>"
    line = lines[lid]
    parts = []
    if line.get("parent"):
        parts.append("from " + link(line["parent"]))
    branches = [o for o, l in lines.items() if l.get("parent") == lid]
    if branches:
        parts.append("branches: " + ", ".join(link(o) for o in branches))
    if line.get("feeds"):
        parts.append("feeds " + ", ".join(link(o) for o in line["feeds"]))
    fed_by = [o for o, l in lines.items() if lid in l.get("feeds", [])]
    if fed_by:
        parts.append("fed by " + ", ".join(link(o) for o in fed_by))
    return "; ".join(parts)


def ahead(line: dict, m: Marks) -> str:
    """What the line does next and what would close it, or that nobody said."""
    missing = "<span class=none>not recorded</span>"
    return (f"<b>Next:</b> {m(line['next']) if line.get('next') else missing}<br>"
            f"<b>Closes when:</b> {m(line['closes_when']) if line.get('closes_when') else missing}")


# After an action the page comes back with ?said=...; show it once, at the top.
SAID = """<script>
(function () {
  var said = new URLSearchParams(location.search).get("said");
  if (!said) return;
  var banner = document.createElement("div");
  banner.className = "said";
  banner.textContent = said;
  document.body.insertBefore(banner, document.body.firstChild);
  history.replaceState(null, "", location.pathname + location.hash);
})();
</script>"""


def plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


ENTRY_TIME = re.compile(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})(:\d{2})?")


def instruction_entries(program: Program, lid: str) -> list[dict]:
    """What the scientist has written in the line's own instruction file,
    oldest first: each entry's heading, when it was written, the question it
    answers (if it quotes one) and its text."""
    path = program.repo / "lines" / lid / "instruction.md"
    if not path.is_file():
        return []
    entries = []
    for entry in path.read_text(errors="replace").split("\n## ")[1:]:
        heading, _, body = entry.partition("\n")
        found = ENTRY_TIME.search(heading)
        at = datetime.strptime(f"{found[1]} {found[2]}{found[3] or ':00'}", "%Y-%m-%d %H:%M:%S") \
            .replace(tzinfo=ZoneInfo(program.timezone)).timestamp() if found else None
        rows = body.strip().splitlines()
        question = " ".join(row[1:].strip() for row in rows if row.startswith(">"))
        text = body.strip()
        if question and "Answer:" in rows:
            text = "\n".join(rows[rows.index("Answer:") + 1:]).strip()
        if text:
            entries.append({"heading": heading.strip(), "at": at, "question": question,
                            "text": text, "to_the_minute": bool(found and not found[3])})
    return entries


def committed(program: Program, rel: str) -> int:
    """When a file last changed on main (Unix seconds), or 0 if it never was
    committed there."""
    entries = file_history(program.repo).get(rel)
    return entries[0][1] if entries else 0


def unfiled(conn: sqlite3.Connection, program: Program, lid: str) -> list[dict]:
    """What the scientist has said from the dashboard that the service hasn't
    written into the line's instruction file yet (it does at its next look)."""
    rows = conn.execute("SELECT at, question, text FROM said WHERE program = ? AND line = ? AND "
                        "filed = 0 ORDER BY id", (program.name, lid)).fetchall()
    return [{"heading": row["at"], "at": datetime.fromisoformat(row["at"]).timestamp(),
             "question": row["question"], "text": row["text"], "to_the_minute": False}
            for row in rows]


CARRIED = 8  # summaries back that an open question is carried from


def open_questions(program: Program, lid: str, summary: tuple[str, dict]) -> list[dict]:
    """The latest run's questions, then those of earlier runs still open: a
    question is asked once and stays until it is answered or the line closes
    it (``questions_closed``). Runs from before lines closed their questions
    aren't reached back into; they re-asked what they still wanted."""
    history = line_documents_by_kind(program)[0].get(lid, [])
    if not history or history[-1][0] != summary[0]:
        history = [summary]
    same = lambda text: " ".join(str(text).split())  # noqa: E731
    found, seen, closed = [], set(), set()
    for rel, doc in reversed(history[-CARRIED:]):
        if rel != summary[0] and "questions_closed" not in doc:
            break  # an older kind of summary: it and what came before aren't carried
        for question in doc.get("questions", []):
            key = same(question["question"])
            if key not in seen and key not in closed:
                seen.add(key)
                found.append(question if rel == summary[0]
                             else {**question, "asked_in": Path(rel).stem})
        closed |= {same(text) for text in doc.get("questions_closed", [])}
    return found


def your_turn(conn: sqlite3.Connection, program: Program, lid: str,
              summary: tuple[str, dict] | None) -> dict:
    """What the line is waiting to hear and what it has been told since its
    last run: ``questions`` pairs each question of the latest run with the
    scientist's answer to it (or None), ``others`` is everything else said
    since."""
    # What counts as new is what no run has been given, not what was written
    # after the last run began: on Dec 2 a run started a minute after Chris
    # wrote, before his words reached the service, so it never had them, and
    # the page then hid them as if it had.
    received = conn.execute(
        "SELECT runs.started FROM events JOIN runs ON runs.id = events.run WHERE "
        "events.program = ? AND events.line = ? AND events.kind = 'instruction' AND "
        "events.status = 'done' ORDER BY runs.id DESC", (program.name, lid)).fetchone()
    summarised = committed(program, summary[0]) if summary else 0
    seen = conn.execute("SELECT 1 FROM events WHERE program = ? AND line = ? AND kind = "
                        "'instruction' AND status = 'seen'", (program.name, lid)).fetchone()
    if received:
        since = datetime.fromisoformat(received["started"]).timestamp()
    elif seen:  # given before the service kept track (the night runner): go by the last run
        last = conn.execute("SELECT started FROM runs WHERE program = ? AND line = ? "
                            "ORDER BY id DESC", (program.name, lid)).fetchone()
        since = datetime.fromisoformat(last["started"]).timestamp() if last else summarised
    else:  # no run has ever been given this line's instruction
        since = 0
    path = program.repo / "lines" / lid / "instruction.md"
    written = committed(program, path.relative_to(program.repo).as_posix()) \
        if path.is_file() else 0
    waiting = conn.execute("SELECT 1 FROM events WHERE program = ? AND line = ? AND kind = "
                           "'instruction' AND status IN ('held', 'pending')",
                           (program.name, lid)).fetchone()

    def is_new(entry: dict) -> bool:
        if entry["at"] is None:  # no time in its heading: go by the file
            return written > since
        # A heading written by hand carries minutes only: an entry in the run's
        # own minute is new only if the service still holds an instruction.
        if entry["to_the_minute"] and entry["at"] < since:
            return entry["at"] + 60 > since and bool(waiting)
        return entry["at"] >= int(since)

    new = [entry for entry in instruction_entries(program, lid) if is_new(entry)] \
        + unfiled(conn, program, lid)
    asked = open_questions(program, lid, summary) \
        if summary and summarised >= answered_after(program) else []
    same = lambda text: " ".join(str(text).split())  # noqa: E731
    ever = {same(e["question"]) for e in instruction_entries(program, lid) if e["question"]}
    questions = []
    for question in asked:
        answers = [e for e in new if same(e["question"]) == same(question["question"])]
        if not answers and same(question["question"]) in ever:
            continue  # answered before, and a run has had the answer since
        questions.append((question, answers[-1] if answers else None))
    asked_texts = {same(question["question"]) for question in asked}
    others = [e for e in new if same(e["question"]) not in asked_texts or not e["question"]]
    return {"questions": questions, "others": others,
            "answered": sum(1 for _, answer in questions if answer)}


def job_counts(open_jobs: list[dict]) -> str:
    states = [str(j.get("state") or "submitted").lower() for j in open_jobs]
    return ", ".join(f"{states.count(state)} {state}" for state in dict.fromkeys(states))


def jobs_badge(key: str, open_jobs: list[dict]) -> str:
    """A second badge for a line whose state is about something else (it has
    questions, its agent is working) while its jobs compute."""
    if key == "jobs" or not open_jobs:
        return ""
    hosts = ", ".join(sorted({j["host"] for j in open_jobs}))
    return (f" <span class='state state-jobs' title='{esc(job_counts(open_jobs))}'>"
            f"{esc(plural(len(open_jobs), 'job'))} on {esc(hosts)}</span>")


def line_state(conn: sqlite3.Connection, program: Program, lid: str, line: dict,
               summary: tuple[str, dict] | None, open_jobs: list[dict],
               notes: list[str]) -> tuple[str, str, str]:
    """Where a line is, as one of a few states: (key, label, detail). The key
    picks the badge's colour; the detail says what happens next."""
    status = line.get("status", "active")
    if status == "proposed":
        return "you", "Proposed by the agent", "yours to make active or drop; it doesn't run until then"
    if status != "active":
        return status, status.capitalize(), ""
    name = program.name
    held = conn.execute("SELECT reason FROM paused_lines WHERE program = ? AND line = ?",
                        (name, lid)).fetchone()
    if held:
        return "stuck", "Stopped: needs fixing", held["reason"]
    running = conn.execute("SELECT stem, started FROM runs WHERE program = ? AND line = ? AND "
                           "ended IS NULL ORDER BY id DESC", (name, lid)).fetchone()
    if running:
        return "running", "Running", f"run {running['stem']} since {local(program, running['started'])}"
    repair = conn.execute("SELECT detail FROM events WHERE program = ? AND line = ? AND kind = "
                          "'repair' AND status = 'pending'", (name, lid)).fetchone()
    if repair:
        return "queued", "Fixing its last run", (
            "its last run's work waits on its branch, out of main, until the next run fixes: "
            + mapview.short(repair["detail"], 220))
    events = conn.execute("SELECT kind, status FROM events WHERE program = ? AND line = ? AND "
                          "status IN ('pending', 'held')", (name, lid)).fetchall()
    if any(e["kind"] == "start" for e in events):
        return "queued", "Starting", "you pressed Start; the run begins within a minute"
    turn = your_turn(conn, program, lid, summary)
    asked, answered, told = len(turn["questions"]), turn["answered"], len(turn["others"])
    saved = answered + told or any(e["status"] == "held" for e in events)
    if asked or saved:
        parts = []
        if asked:
            parts.append(f"{answered} of {plural(asked, 'question')} answered")
        if told:
            parts.append(f"{plural(told, 'instruction')} saved")
        if saved:
            what = "Nothing runs until you press Start."
        elif events or open_jobs:
            what = ("It isn't stopped: its jobs keep computing and it runs again when one "
                    "ends, taking its stated defaults.")
        else:
            what = "Nothing runs until you press Start."
        label = ("Ready when you are" if asked <= answered else
                 "Waiting on you" if saved or not (events or open_jobs) else
                 f"Has {plural(asked - answered, 'question')} for you")
        return "you", label, ", ".join(parts or ["your instructions are saved"]) + ". " + what
    if events:
        why = next((n.removeprefix("waiting: ") for n in notes
                    if n.startswith(f"waiting: {lid} ")), "starts at the service's next look")
        return "queued", "Next agent run queued", why
    if open_jobs:
        hosts = ", ".join(sorted({j["host"] for j in open_jobs}))
        away = pull.away_notes(program, open_jobs)
        if away:
            return "jobs", f"{plural(len(open_jobs), 'job')} on {hosts}", \
                f"{job_counts(open_jobs)}. " + "; ".join(away)
        return "jobs", f"{plural(len(open_jobs), 'job')} on {hosts}", \
            (f"{job_counts(open_jobs)}, as of the service's last look. Nothing is stuck: the "
             "agent is idle while they compute and runs again when one ends")
    return "idle", "Idle", "nothing queued; it runs when you press Start on its page"


def badge(state: tuple[str, str, str]) -> str:
    key, label, detail = state
    return (f"<span class='state state-{esc(key)}'>{esc(label)}</span>"
            + (f"<br><span class=meta>{esc(detail)}</span>" if detail else ""))


def page(title: str, body: str, refresh: bool = False) -> str:
    return ("<!doctype html><html lang=en><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width, initial-scale=1'>"
            + ("<meta http-equiv=refresh content=60>" if refresh else "")
            + f"<title>{esc(title)}</title><style>{STYLE}</style></head><body>{body}"
            + (ACT if "<form class='act" in body else "") + SAID + "</body></html>")


LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")


def separate_lists(text: str) -> str:
    """A blank line before a list that follows a paragraph line. Most Markdown
    (and the agent's) starts a list without one; Python-Markdown needs it."""
    out, fenced, previous = [], False, ""
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        elif (not fenced and LIST_ITEM.match(line) and previous.strip()
              and not LIST_ITEM.match(previous) and not previous.startswith((" ", "\t"))):
            out.append("")
        out.append(line)
        previous = line
    return "\n".join(out)


def render_markdown(text: str) -> str:
    """Markdown as HTML, with any raw HTML in it shown as text, not run."""
    text = separate_lists(text)
    md = markdown.Markdown(extensions=["tables", "fenced_code", "sane_lists"])
    md.preprocessors.deregister("html_block")
    md.inlinePatterns.deregister("html")
    return md.convert(text)


def render_file(path: Path, m: Marks | None = None) -> str:
    """A document's contents as HTML: Markdown rendered, JSON laid out, other
    text as is."""
    if path.stat().st_size > MAX_DOC_BYTES:
        return f"<p class=none>{path.stat().st_size // 1_000_000} MB: too big to show here.</p>"
    raw = path.read_bytes()
    try:
        text = raw.decode()
    except UnicodeDecodeError:
        return "<p class=none>Not a text file.</p>"
    if path.suffix == ".md":
        return link_html(render_markdown(text), m) if m else render_markdown(text)
    if path.suffix == ".json":
        try:
            text = json.dumps(json.loads(text), indent=2, ensure_ascii=False)
        except ValueError:
            pass
    return f"<pre>{esc(text)}</pre>"


PIN_KINDS = (".md", ".txt", ".svg", ".png", ".jpg")
# Offered on a line's page; any model id can be set in the line's record.
MODELS = ("claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5")


def pin_file(program: Program, lid: str, slug: str) -> str | None:
    """Where a pinned item's file is, if the line has made it."""
    for kind in PIN_KINDS:
        rel = f"lines/{lid}/pinned/{slug}{kind}"
        if (program.repo / rel).is_file():
            return rel
    return None


def pin_versions(program: Program, rel: str) -> list[tuple[str, int, str]]:
    """Every version of a pinned file, oldest first: (commit, when, what the
    commit said changed). Main's own history, so a line's work counts from
    when it was merged."""
    return list(reversed(file_history(program.repo).get(rel, [])))


def pin_body(raw: bytes, kind: str, image: str, m: Marks | None = None) -> str:
    """A pinned file's contents as HTML; an image is shown from ``image``."""
    if kind in (".svg", ".png", ".jpg"):
        return f"<img class=pin-img src='{esc(image)}' alt=''>"
    text = raw.decode(errors="replace")
    if kind != ".md":
        return f"<pre>{esc(text)}</pre>"
    return link_html(render_markdown(text), m) if m else render_markdown(text)


def pin_block(program: Program, lid: str, pin: dict, m: Marks) -> str:
    """A pinned item on its line's page: the latest version, and the way to
    the earlier ones."""
    head = f"<b>{esc(pin['title'])}</b>"
    rel = pin_file(program, lid, pin["slug"])
    versions = pin_versions(program, rel) if rel else []
    if not versions:
        return (f"<div class=card>{head}<p class=none>Not made yet: the line makes it at its "
                f"next run.</p><p class=meta>It must show: {m(pin['about'])}</p></div>")
    count, kind = len(versions), Path(rel).suffix
    folder = f"../pins/{esc(lid)}/{esc(pin['slug'])}"
    earlier = f" · <a href='{folder}/{count - 1}.html'>← previous version</a>" if count > 1 else ""
    return (f"<div class=card>{head} <span class=meta>version {count} of {count}, "
            f"{esc(when(versions[-1][1], program.timezone))}{earlier} · "
            f"<a href='{folder}/{count}.html'>on its own page</a></span>"
            f"<div class=pinbox>{pin_body((program.repo / rel).read_bytes(), kind, f'{folder}/{count}{kind}', m)}"
            "</div></div>")


def write_pins(base: Path, program: Program, lid: str, line: dict, m: Marks) -> None:
    """A page per version of each pinned item, each linked to the one before
    and after. Written again only when a new version appears."""
    for slug, pin in line.get("pinned", {}).items():
        rel = pin_file(program, lid, slug)
        versions = pin_versions(program, rel) if rel else []
        folder = base / "pins" / lid / slug
        made = folder / f"{len(versions)}.linked.html"  # the name changes when the layout does
        if not versions or made.exists():
            continue
        folder.mkdir(parents=True, exist_ok=True)
        made.write_text("")
        here = m.at("../../../")
        count, kind = len(versions), Path(rel).suffix
        for number, (sha, at, subject) in enumerate(versions, 1):
            raw = show(program.repo, sha, rel) or b""
            if kind in (".svg", ".png", ".jpg"):
                (folder / f"{number}{kind}").write_bytes(raw)
            older = f"<a href='{number - 1}.html'>← earlier</a>" if number > 1 \
                else "<span class=none>← earlier</span>"
            newer = f"<a href='{number + 1}.html'>later →</a>" if number < count \
                else "<span class=none>later →</span>"
            body = (f"<p class=meta><a href='../../../lines/{esc(lid)}.html'>← {esc(lid)} "
                    f"{esc(line.get('name', ''))}</a></p><h1>{esc(pin['title'])}</h1>"
                    f"<p class=pin-nav>{older} <b>Version {number} of {count}</b>, "
                    f"{esc(when(at, program.timezone))} {newer}</p>"
                    f"<p class=meta>What changed: {esc(subject)}</p>"
                    f"<div class=doc>{pin_body(raw, kind, f'{number}{kind}', here)}</div>")
            (folder / f"{number}.html").write_text(page(f"{pin['title']} · {lid}", body))


def line_documents(program: Program, lid: str, line: dict) -> list[tuple[str, str]]:
    """(path, kind) for every file the line keeps or its records point to.
    Code branches and other things that aren't files come back with kind and
    no page."""
    found: dict[str, str] = {}
    folder = program.repo / "lines" / lid
    if folder.is_dir():
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                found[path.relative_to(program.repo).as_posix()] = (
                    "progress" if path.name == "progress.md" else "document")
    for kind, rel in line.get("arts", []):
        found.setdefault(rel, kind)
    return list(found.items())


def is_repo_file(program: Program, rel: str) -> bool:
    path = (program.repo / rel).resolve()
    return path.is_relative_to(program.repo.resolve()) and path.is_file()


def local(program: Program, iso: str | None) -> str:
    """A stored time, in the program's timezone."""
    if not iso:
        return "running"
    return f"{datetime.fromisoformat(iso).astimezone(ZoneInfo(program.timezone)):%b %-d %H:%M}"


def when(epoch: float, zone: str = "UTC") -> str:
    moment = datetime.fromtimestamp(epoch, timezone.utc).astimezone(ZoneInfo(zone))
    days = (datetime.now(timezone.utc) - moment).days
    ago = "today" if days == 0 else "yesterday" if days == 1 else f"{days} days ago"
    return f"{moment:%b %-d} ({ago})"


def last_heard(program: Program, lid: str, line: dict, summaries: list[tuple[str, dict]],
               runs: list) -> float:
    """When the line last said anything: its newest summary, note or service run."""
    moments = [committed(program, rel) for rel, _ in summaries[-1:]]
    moments += [datetime.fromisoformat(n["at"]).timestamp() for n in line.get("notes", [])[-1:]]
    moments += [datetime.fromisoformat(r["started"]).timestamp() for r in runs
                if r["line"] == lid][:1]
    return max(moments, default=0)


def discuss_link(program: Program, lid: str, name: str, latest: str | None,
                 reviewed: bool = True) -> str:
    """A claude:// link that opens a Code tab session in the scientist's clone
    (the same path as the service's, which mirrors the Mac's layout)."""
    reads = [f"lines/{lid}/progress.md"]
    if latest:
        reads.append(f"sessions/{latest}.json")
        if reviewed:
            reads.append(f"reviews/{latest}.json")
    prompt = (f"Run `git pull` first. Then let's discuss line {lid} ({name}) of the "
              f"{program.name} research program. Read {', '.join(reads)} and wait for my "
              "questions. Don't change, commit or push anything in this folder. If we settle "
              "on an instruction, give me its final text in one block I can copy, and tell me "
              f"to paste it into the \"Anything else?\" box on {lid}'s page on the dashboard, "
              "press Save, then Start when I'm ready. That is the one way an instruction reaches "
              "the line, so nothing can be lost between a push and Start.")
    return (f"claude://code/new?folder={quote(str(program.repo))}&q={quote(prompt)}")


_DOCUMENTS: dict[str, tuple[tuple, tuple[dict, dict]]] = {}


def line_documents_by_kind(program: Program) -> tuple[dict, dict]:
    """Every session summary and review per line, oldest first by file name.
    Read again only when a file was added or changed."""
    files = [path for folder in ("sessions", "reviews")
             for path in (program.repo / folder).glob("*.json")]
    mark = (len(files), max((path.stat().st_mtime_ns for path in files), default=0))
    kept = _DOCUMENTS.get(str(program.repo))
    if kept and kept[0] == mark:
        return kept[1]
    found = _read_documents(program)
    _DOCUMENTS[str(program.repo)] = (mark, found)
    return found


def _read_documents(program: Program) -> tuple[dict, dict]:
    out = {}
    for folder, schema in (("sessions", "session-summary.schema.json"),
                           ("reviews", "review.schema.json")):
        found, _ = documents(program, folder, schema, validate=False)
        by_line: dict[str, list[tuple[str, dict]]] = {}
        for rel, doc in sorted(found, key=lambda item: run_order(item[0])):
            if doc.get("line_id"):
                by_line.setdefault(doc["line_id"], []).append((rel, doc))
        out[folder] = by_line
    return out["sessions"], out["reviews"]


def latest_documents(program: Program) -> tuple[dict, dict]:
    """The newest session summary and review per line, by file name."""
    sessions, reviews = line_documents_by_kind(program)
    return ({lid: docs[-1] for lid, docs in sessions.items()},
            {lid: docs[-1] for lid, docs in reviews.items()})


def run_order(rel: str) -> tuple[str, int]:
    """sessions/2026-11-23-L0013-2.json sorts after sessions/2026-11-23-L0013.json."""
    stem = Path(rel).stem
    parts = stem.split("-")
    number = int(parts[-1]) if len(parts) == 5 and parts[-1].isdigit() else 1
    return ("-".join(parts[:3]), number)


def answered_after(program: Program) -> int:
    """When the newest instruction file was committed: questions from runs
    committed before it are taken as answered by it."""
    files = sorted((program.repo / "instructions").glob("20*.md"))
    return committed(program, files[-1].relative_to(program.repo).as_posix()) if files else 0


def verdict_counts(review: dict) -> str:
    verdicts = [r["verdict"] for r in review.get("reviews", [])]
    return " ".join(f"<span class={'good' if v == 'holds' else 'bad'}>{verdicts.count(v)} {v}</span>"
                    for v in ("holds", "doubtful", "broken") if verdicts.count(v)) \
        or "<span class=none>no claims to check</span>"


# Groups of the home page, in order: (state keys, heading).
GROUPS = [(("stuck",), "Stopped: needs fixing"), (("you",), "Waiting on you"),
          (("running",), "Agent working now"),
          (("jobs",), "Jobs computing, agent idle until one ends"),
          (("queued",), "Next agent run queued"),
          (("idle",), "Idle")]


def program_section(conn: sqlite3.Connection, program: Program, notes: list[str]) -> str:
    """The home page's part for one program: its lines, grouped by what state
    each is in. Nothing is answered here; each line's page has its story and
    its questions."""
    records, _ = load_ledger(program, history=False, validate=False)
    lines = fold_lines(records.get("lines.jsonl", []))
    all_sessions, _ = line_documents_by_kind(program)
    sessions, reviews = latest_documents(program)
    m = Marks(program, lines, program_terms(records), f"{program.name}/", records)
    open_jobs = [j for j in cluster.load_jobs(program) if not j.get("ended_at")]
    runs = conn.execute("SELECT * FROM runs WHERE program = ? ORDER BY id DESC",
                        (program.name,)).fetchall()
    out = [f"<h2>{esc(program.name)}</h2>",
           f"<p class=meta>{esc(program.title)} · <a href='{esc(program.name)}/map.html'>"
           f"program map</a> · <a href='{esc(program.name)}/terms.html'>terms</a></p>"]
    paused = conn.execute("SELECT at, reason FROM paused WHERE program = ?",
                          (program.name,)).fetchone()
    trouble = []
    if paused:
        trouble.append(f"<b>The whole program is paused</b> since {esc(local(program, paused['at']))}: "
                       f"{m(paused['reason'])}<br><span class=meta>Fix it in the service's "
                       f"clone, then <code>program serve --resume {esc(program.name)}</code>"
                       "</span>" + form(program, "resume", "Resume"))
    trouble += [m(note) for note in notes if note.startswith(("job problem:", "error"))]
    trouble += [esc(note[:1].upper() + note[1:]) for note in pull.away_notes(program, open_jobs)]
    if trouble:
        out += ["<div class=needs>"] + [f"<div class='card bad'>{text}</div>" for text in trouble] \
            + ["</div>"]

    INACTIVE = ("paused", "closed", "dropped")
    order = mapview.tree_order(lines)  # each line followed by its branches

    def indent(lid: str) -> int:
        """How far in a row sits: one step per ancestor that is itself shown."""
        steps, parent = 0, lines[lid].get("parent")
        while parent in lines:
            steps += lines[parent].get("status", "active") not in INACTIVE
            parent = lines[parent].get("parent")
        return steps

    rows: dict[str, str] = {}
    keys: dict[str, str] = {}
    for lid, line in sorted(lines.items()):
        session, review = sessions.get(lid), reviews.get(lid)
        jobs = [j for j in open_jobs if j.get("line_id") == lid]
        key, label, detail = line_state(conn, program, lid, line, session, jobs, notes)
        what = line.get("purpose") or line.get("state") or line.get("question") or ""
        facts = []
        if line.get("next") and key not in ("closed", "dropped"):
            facts.append(f"<b>Next:</b> {m(line['next'])}")
        if session:
            reviewed = review and Path(review[0]).stem == Path(session[0]).stem
            facts.append("Last run " + esc(Path(session[0]).stem[:10]) + ": "
                         + (f"checker {verdict_counts(review[1])}" + (
                             f", <span class=bad>{plural(len(review[1]['findings']), 'finding')}"
                             "</span>" if review[1].get("findings") else "") if reviewed
                            else "<span class=warn>not checked</span>"))
        heard = last_heard(program, lid, line, all_sessions.get(lid, []), runs)
        quiet = heard and (datetime.now(timezone.utc).timestamp() - heard) > QUIET_DAYS * 86400
        if heard:
            facts.append(f"<span class={'warn' if quiet and key == 'idle' else 'meta'}>last heard "
                         f"{esc(when(heard, program.timezone))}</span>")
        sig = signature(line, session[0] if session else None, review[0] if review else None)
        href = f"{esc(program.name)}/lines/{esc(lid)}.html"
        keys[lid] = key
        parent = line.get("parent") if line.get("parent") in lines else None
        branches = [o for o, other in lines.items() if other.get("parent") == lid
                    and other.get("status", "active") not in INACTIVE]
        family = []
        if parent:
            family.append(f"branch of <a href='{esc(program.name)}/lines/{esc(parent)}.html'>"
                          f"{esc(parent)} {esc(lines[parent].get('name', ''))}</a>")
        if branches:
            family.append(f"{plural(len(branches), 'branch').replace('branchs', 'branches')} below")
        hidden = " inactive' hidden" if key in INACTIVE else "'"
        rows[lid] = (
            f"<div id='{esc(lid)}' class='row{hidden} style='margin-left:{indent(lid) * 28}px' "
            f"data-line='{esc(program.name)}/{esc(lid)}' data-sig='{sig}'>"
            f"<div class=row-head><a href='{href}'><b>{esc(lid)}</b> · {esc(line.get('name', ''))}"
            f"</a><span class=new hidden>new</span> <span class='state state-{esc(key)}'>"
            f"{esc(label)}</span>{jobs_badge(key, jobs)}"
            + (f" <span class=meta>{' · '.join(family)}</span>" if family else "") + "</div>"
            + (f"<div class=row-now>{m(detail[:1].upper() + detail[1:])}</div>" if detail else "")
            + f"<div class=row-what>{m(mapview.short(what, 260))}</div>"
            + (f"<div class='meta row-facts'>{' · '.join(facts)}</div>" if facts else "")
            + "</div><!--/row-->")
    # First, who is in which state, each a link down to its row; then every
    # line once, each followed by its branches, indented under it.
    out.append("<div class=tally>")
    for wanted, heading in GROUPS:
        group = [lid for lid in sorted(lines) if keys[lid] in wanted]
        if group:
            out.append(f"<p><b>{esc(heading)} ({len(group)}):</b> " + ", ".join(
                f"<a href='#{esc(lid)}'>{esc(lid)} {esc(lines[lid].get('name', ''))}</a>"
                for lid in group) + "</p>")
    out.append("</div>")
    rest = sum(1 for lid in lines if keys[lid] in INACTIVE)
    if lines:
        out.append("<h3>Lines, each with its branches under it</h3>")
    if rest:  # directly before the rows: the page's script finds them from here
        out.append(f"<label class=meta><input type=checkbox class=show-inactive> Show the "
                   f"{rest} paused, closed and dropped lines</label>")
    out.append("<div class=tree>" + "\n".join(rows[line["id"]] for line in order) + "</div>")
    if not lines:
        out.append("<p class=none>No lines yet.</p>")
    out.append(MARK_NEW)
    return "\n".join(out)


def run_story(program: Program, m: Marks, rel: str, doc: dict, review: tuple[str, dict] | None,
              run, base: str) -> str:
    """One run, told in order: what the agent reported, then what the checker
    made of it (or that it wasn't checked, and why)."""
    out = [f"<p><b>{m(doc.get('headline', ''))}</b></p>"]
    if doc.get("answers"):
        out.append("<details><summary>The agent's replies to the "
                   f"{plural(len(doc['answers']), 'thing')} you had asked</summary>")
        for answer in doc["answers"]:
            status = answer["status"].replace("_", " ")
            out.append(f"<div class=reply><span class=meta>You asked:</span> {m(answer['asked'])}"
                       f"<br><span class=meta>The agent ({esc(status)}):</span> "
                       f"{m(answer['answer'])}</div>")
        out.append("</details>")
    out.append(f"<p class=meta><a href='{esc(base)}docs/{esc(rel)}.html'>The run's full "
               "summary</a></p>")
    out.append("<p class=who>The checker (a second agent that tries to break the run's claims)</p>")
    if review:
        review_rel, checked = review
        said = [part.strip() for part in checked.get("summary", "").splitlines() if part.strip()]
        if said and len(said[0]) > 500:  # a first paragraph that is itself a wall: lead with two sentences
            sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", said[0])
            said[:1] = [" ".join(sentences[:2]), " ".join(sentences[2:])] if len(sentences) > 2 \
                else said[:1]
        out.append(f"<p>{m(said[0]) if said else ''}</p>")
        for finding in checked.get("findings", []):
            out.append(f"<div class='reply finding'><b>{m(finding['title'])}</b>"
                       f"{prose(finding['detail'], m)}"
                       + (f"<p><span class=meta>What to do:</span> {m(finding['action'])}</p>"
                          if finding.get("action") else "") + "</div>")
        if checked.get("checked"):
            out.append(f"<details><summary>{plural(len(checked['checked']), 'thing')} it checked "
                       "that hold</summary><ul>"
                       + "".join(f"<li>{m(item)}</li>" for item in checked["checked"])
                       + "</ul></details>")
        if len(said) > 1:
            out.append("<details><summary>The rest of the checker's account</summary>"
                       + "".join(f"<p>{m(part)}</p>" for part in said[1:]) + "</details>")
        out.append(f"<p class=meta><a href='{esc(base)}docs/{esc(review_rel)}.html'>The full "
                   "review</a></p>")
        for item in checked.get("reviews", []):
            kind = "good" if item["verdict"] == "holds" else "bad"
            out.append(f"<div class=reply><span class={kind}><b>{esc(item['verdict'])}</b></span>: "
                       f"{m(item.get('plain_claim', ''))}"
                       + (f"<br><span class=meta>{m(item['what_would_resolve'])}</span>"
                          if item.get("what_would_resolve") else "") + "</div>")
    else:
        problems = json.loads(run["problems"] or "[]") if run else []
        why = ("The run stopped on a problem (" + "; ".join(problems) + ") and was put right "
               "afterwards, so the checker's step never ran.") if problems else \
            "There is no review of this run."
        out.append(f"<p class=warn>Not checked. {esc(why)}</p>")
    return "\n".join(out)


def line_page(conn: sqlite3.Connection, program: Program, lid: str, line: dict,
              summaries: list[tuple[str, dict]], reviews: list[tuple[str, dict]],
              notes: list[str], lines: dict[str, dict] | None = None,
              m: Marks | None = None, states: dict[str, tuple[str, str, str]] | None = None) -> str:
    """One line, read top to bottom: its state in a sentence, what it is for,
    where it stands, its latest run with the checker's view, the scientist's
    turn, then earlier runs. A bar at the foot of the window says what will run and holds Start.
    Everything else is folded under More."""
    lines = lines or {lid: line}
    m = m or Marks(program, lines, [], "../")
    experiment_lines = m.experiment_lines
    runs = conn.execute("SELECT * FROM runs WHERE program = ? AND line = ? ORDER BY id DESC",
                        (program.name, lid)).fetchall()
    by_stem = {r["stem"]: r for r in runs}
    reviewed = {Path(rel).stem: (rel, doc) for rel, doc in reviews}
    open_jobs = [j for j in cluster.load_jobs(program)
                 if not j.get("ended_at") and j.get("line_id") == lid]
    heard = last_heard(program, lid, line, summaries, runs)
    latest = summaries[-1] if summaries else None
    key, label, detail = state_now = line_state(conn, program, lid, line, latest, open_jobs, notes)
    stem = Path(latest[0]).stem if latest else None
    status = line.get("status", "active")
    discuss = (f"<a href='{esc(discuss_link(program, lid, line.get('name', lid), stem, stem in reviewed))}'>"
               "Discuss it in a Claude thread</a>")
    sig = signature(line, latest[0] if latest else None, reviews[-1][0] if reviews else None)
    out = [mark_seen(f"{program.name}/{lid}", sig),
           "<p class=meta><a href='../../index.html'>← all lines</a></p>",
           f"<h1>{esc(lid)} · {esc(line.get('name', ''))}</h1>",
           f"<p class=now><span class='state state-{esc(key)}'>{esc(label)}</span>{jobs_badge(key, open_jobs)} {m(detail[:1].upper() + detail[1:])}</p>"]
    if line.get("model"):
        out.append(f"<p class=meta>Its worker runs on <b>{esc(line['model'])}</b>, set for this "
                   "line (change it under More).</p>")
    if key == "stuck":
        out.append("<div class=needs><div class='card bad'>Fix it in the line's worktree, then "
                   f"<code>program serve --resume {esc(program.name)}:{esc(lid)}</code>"
                   + form(program, "resume", f"Resume {lid}", lid) + "</div></div>")

    parent = line.get("parent") if line.get("parent") in lines else None
    if parent:
        out.insert(3, f"<p class=meta>A branch of <a class=line href='{esc(parent)}.html'>"
                      f"{esc(parent)} {esc(lines[parent].get('name', ''))}</a></p>")
    out.append("<h3>What this line is for</h3>")
    if line.get("purpose"):
        out.append(prose(line["purpose"], m))
    else:
        out.append("<p class=none>The agent hasn't written this yet; it will at the line's "
                   "next run.</p>")
        if line.get("reason"):
            out.append(f"<p><span class=meta>Why it was opened:</span> {m(line['reason'])}</p>")
    if line.get("question"):
        source = esc(line.get("question_source") or "the question it was opened with")
        out.append(f"<blockquote>{m(line['question'])}<br><span class=meta>{source}</span>"
                   "</blockquote>")
    branches = [(other, lines[other]) for other in sorted(lines)
                if lines[other].get("parent") == lid]
    if branches:
        out.append(f"<h3>Its branches ({len(branches)})</h3>")
        for other, branch in branches:
            b_key, b_label, b_detail = (states or {}).get(other) or (
                branch.get("status", "active"), branch.get("status", "active").capitalize(), "")
            what = branch.get("purpose") or branch.get("state") or branch.get("question") or ""
            out.append(
                f"<div class=row><div class=row-head><a href='{esc(other)}.html'><b>{esc(other)}"
                f"</b> · {esc(branch.get('name', ''))}</a> <span class='state state-{esc(b_key)}'>"
                f"{esc(b_label)}</span></div>"
                + (f"<div class=row-now>{m(b_detail[:1].upper() + b_detail[1:])}</div>"
                   if b_detail else "")
                + f"<div class=row-what>{m(mapview.short(what, 220))}</div></div>")
    out += ["<h3>Where it stands</h3>",
            state_list(line, m),
            f"<p>{ahead(line, m)}</p>"]
    if open_jobs:
        out.append("<p><b>Jobs running:</b> " + "; ".join(
            f"{esc(j['experiment_id'])} job {esc(j['job_id'])} on {esc(j['host'])} "
            f"({esc(j.get('state', ''))} {esc(j.get('elapsed', ''))})" for j in open_jobs) + "</p>")
        out += [f"<p class=meta>{esc(note[:1].upper() + note[1:])}</p>"
                for note in pull.away_notes(program, open_jobs)]

    if line.get("pinned"):
        out.append("<h3>Always on this line</h3>")
        out += [pin_block(program, lid, pin, m) for pin in line["pinned"].values()]

    out.append("<h3>Its latest run</h3>")
    if not summaries:
        out.append("<p class=none>No runs yet.</p>")
    told = [(rel, doc) for rel, doc in reversed(summaries)]
    earlier = []
    for index, (rel, doc) in enumerate(told[:6]):
        name = Path(rel).stem
        story = run_story(program, m, rel, doc, reviewed.get(name), by_stem.get(name), "../")
        if index == 0:
            out.append(f"<div class=card><p class=meta>{esc(name)}</p>{story}</div>")
        else:
            check = verdict_counts(reviewed[name][1]) if name in reviewed \
                else "<span class=warn>not checked</span>"
            earlier.append(f"<details class=card><summary><span class=meta>{esc(name)}</span> "
                           f"{esc(mapview.short(doc.get('headline', ''), 150))} · {check}"
                           f"</summary>{story}</details>")

    turn = your_turn(conn, program, lid, latest)
    acts = bool(actions.token())
    out.append("<h3 id=your-turn>Your turn</h3>")
    if key == "running":
        out.append("<p class=warn>This line is running now. Anything you save here is kept and "
                   "goes to its <b>next</b> run, not the one in progress. The questions below "
                   "are from its last finished run; the run in progress may replace them.</p>")
    if status == "proposed":
        pins = "; ".join(esc(pin["title"]) for pin in line.get("pinned", {}).values())
        defined = [("What it is for", line.get("purpose")), ("Closes when", line.get("closes_when")),
                   ("Always shows", pins)]
        missing = "<span class=warn>not said yet</span>"
        need = "" if line.get("purpose") else " required"
        write = ("Change what it is for, if you want (otherwise the above stands)"
                 if line.get("purpose") else "What this line is for, in your words. It can't "
                 "start without this")
        out.append("<div class='card turn'>The agent proposed this line. It runs only if you "
                   "make it active, and it starts with a definition:<ul>"
                   + "".join(f"<li><b>{label}:</b> {m(value) if label != 'Always shows' else value}"
                             f"</li>" if value else f"<li><b>{label}:</b> {missing}</li>"
                             for label, value in defined) + "</ul>"
                   + form(program, "line-status", "Make it active", lid,
                          f"<textarea name=purpose{need} placeholder='{write}'></textarea>",
                          status="active")
                   + form(program, "line-status", "Drop it", lid, status="dropped")
                   + "<p class=meta>To add something it should always show, pin it under More "
                   "before or after making it active.</p></div>")
    elif status != "active":
        out.append(f"<p class=none>This line is {esc(status)}; reopen it under More to "
                   "instruct it.</p>")
    else:
        if not turn["questions"] and not turn["others"]:
            out.append("<p class=meta>The line has no questions for you. Tell it something "
                       "below if you want, or just press Start.</p>")
        for number, (question, answer) in enumerate(turn["questions"], 1):
            box = form(program, "instruct", "Save answer", lid,
                       "<textarea name=text required placeholder='Your answer. Saving starts "
                       "nothing.'></textarea>", question=question["question"], anchor="your-turn")
            carried = (f" <span class=meta>(asked in {esc(question['asked_in'])}, still open)"
                       "</span>" if question.get("asked_in") else "")
            head = (f"<b>Question {number} of {len(turn['questions'])}.</b>{carried} "
                    f"{m(question['question'])}<br><span class=meta>Why it matters: "
                    f"{m(question['why_it_matters'])}<br>If you don't answer: "
                    f"{m(question['default_if_unanswered'])}</span>")
            if answer:
                change = f"<details><summary>Change your answer</summary>{box}</details>" if box else ""
                out.append(f"<div class='card turn done'>{head}<p class=answered><span class=good>"
                           f"✓ You answered:</span> {esc(answer['text'])}</p>{change}</div>")
            else:
                out.append(f"<div class='card turn'>{head}{box}</div>")
        if turn["others"]:
            out.append("<div class='card turn done'><b>Also saved for its next run</b><ul>"
                       + "".join(f"<li>{esc(e['text'])}" + (
                           f"<br><span class=meta>in reply to: {esc(e['question'])}</span>"
                           if e["question"] else "") + "</li>" for e in turn["others"])
                       + "</ul></div>")
        more = form(program, "instruct", "Save", lid,
                    "<textarea name=text required placeholder='Anything else for this line. "
                    "Saving starts nothing.'></textarea>", anchor="your-turn")
        if more:
            out.append(f"<div class=card><b>Anything else?</b>{more}"
                       f"<p class=meta>Or {discuss}.</p></div>")
        elif not acts:
            out.append(f"<p class=meta>This page is read-only. {discuss}.</p>")

    if earlier:
        out += ["<h3>Earlier runs, newest first</h3>", *earlier]

    out.append("<details class=more><summary>More: documents, earlier runs, notes, pause or "
               "close</summary>")
    links = related(lines, lid, "../")
    out.append(f"<p class=meta>{esc(status)} · last heard "
               f"{esc(when(heard, program.timezone)) if heard else 'never'}"
               + (f" · {links}" if links else "") + f" · {discuss}</p>")
    docs = line_documents(program, lid, line)
    out.append("<h3>Documents</h3>")
    if docs:
        out.append("<ul>")
        for rel, kind in docs:
            if is_repo_file(program, rel):
                out.append(f"<li><a href='../docs/{esc(rel)}.html'>{esc(rel)}</a> "
                           f"<span class=meta>{esc(kind)}</span></li>")
            else:
                out.append(f"<li><code>{esc(rel)}</code> <span class=meta>{esc(kind)}</span></li>")
        out.append("</ul>")
    else:
        out.append("<p class=none>None yet.</p>")
    mine = [eid for eid, (_, _, what) in m.ids.items()
            if eid.startswith("E") and experiment_lines.get(eid) == lid]
    if mine:
        out.append("<h3>Its experiments, newest first</h3><ul>")
        out += [f"<li>{m(eid)} {esc(m.ids[eid][2].removeprefix('Experiment: '))}</li>"
                for eid in reversed(mine)]
        out.append("</ul>")
    progress = program.repo / "lines" / lid / "progress.md"
    if progress.is_file():
        out += ["<h3>Progress notes</h3>", f"<div class=doc>{render_file(progress, m)}</div>"]
    if len(told) > 6:
        out.append("<h3>Older runs</h3><table><tr><th>Run</th><th>Headline</th></tr>")
        out += [f"<tr><td><a href='../docs/{esc(rel)}.html'>{esc(Path(rel).stem)}</a></td>"
                f"<td>{m(doc.get('headline', ''))}</td></tr>" for rel, doc in told[6:]]
        out.append("</table>")
    failed = [r for r in runs[:10] if json.loads(r["problems"] or "[]")]
    if failed:
        out.append("<h3>Service runs with problems</h3><ul>")
        out += [f"<li>{esc(r['stem'])}: {esc('; '.join(json.loads(r['problems'])))}</li>"
                for r in failed]
        out.append("</ul>")
    if line.get("notes"):
        out.append("<h3>Notes</h3>")
        out += [f"<div class=card><span class=meta>{esc(n.get('night', n['at'][:10]))}, "
                f"{esc(n['by'])}</span><br>{m(n.get('text', ''))}</div>"
                for n in reversed(line["notes"][-8:])]
    why = "<textarea name=comment required placeholder='Why? Saved as your note on the line'></textarea>"
    changes = {"active": [("closed", f"Close {lid}", why), ("paused", f"Pause {lid}", why)],
               "paused": [("active", f"Resume {lid} (make it active)", ""),
                          ("closed", f"Close {lid}", why)],
               "closed": [("active", f"Reopen {lid}", "")],
               "dropped": [("active", f"Reopen {lid}", "")]}
    forms = [form(program, "line-status", button, lid, fields, status=to)
             for to, button, fields in changes.get(status, [])]
    if any(forms):
        out += [f"<h3>This line is {esc(status)}</h3>", *forms]
    usual = " ".join(with_model(program.runs["agent"], None))
    on = line.get("model")
    choices = "".join(
        f"<option value='{esc(value)}'{' selected' if value == (on or '') else ''}>{esc(text)}</option>"
        for value, text in [("", f"the program's ({usual})"), *((name, name) for name in MODELS)])
    modelling = form(program, "model", "Set model", lid, f"<select name=model>{choices}</select>")
    if modelling:
        out += ["<h3>The model this line runs on</h3>",
                f"<p class=meta>Now: {esc(on) if on else 'the program model'}. Only the worker "
                "changes; the checker keeps the program's, so the line's work is still checked "
                "independently. A larger model uses more of the usage limit per run.</p>",
                modelling]
    pinning = form(program, "pin", "Pin it", lid,
                   "<input name=title required maxlength=80 placeholder='What to pin, for "
                   "example: Current algorithm (pseudocode)'>"
                   "<textarea name=about required placeholder='What it must show. The line makes "
                   "it at its next run, keeps it current, and its earlier versions stay "
                   "readable.'></textarea>")
    if pinning:
        out += ["<h3>Pin something to this line</h3>", pinning]
        out += [form(program, "unpin", f"Unpin {pin['title']}", lid, slug=slug)
                for slug, pin in line.get("pinned", {}).items()]
    out.append("</details>")
    branching = form(program, "branch", "Open the new line", lid,
                     "<input name=name required minlength=2 maxlength=40 placeholder='Its name, "
                     "a few words'>"
                     "<textarea name=purpose required placeholder='What the new line is for, in "
                     "your words: what it should find out or build, and why. This is its "
                     "definition and its first instruction.'></textarea>"
                     "<textarea name=closes_when required placeholder='What would close it: the "
                     "result or decision that ends it, and what would keep it going'></textarea>"
                     "<input name=pin_title maxlength=80 placeholder='Optional: something it "
                     "should always show, for example Current algorithm (pseudocode)'>"
                     "<textarea name=pin_about placeholder='Optional: what that must show (left empty, "
                     "what the line is for, above)'>"
                     "</textarea>")
    if branching:
        out.append(f"<details class=more><summary>Branch a new line from {esc(lid)}</summary>"
                   f"<p class=meta>The new line is yours and active at once, with {esc(lid)} as "
                   "its parent. Nothing runs until you press Start on its page.</p>"
                   f"{branching}</details>")

    if status == "active":
        can_start = acts and key != "stuck" and label != "Starting"
        again = conn.execute("SELECT 1 FROM events WHERE program = ? AND line = ? AND kind = "
                             "'start' AND status = 'pending'", (program.name, lid)).fetchone()
        if key == "you" or key == "idle":
            asked, answered = len(turn["questions"]), turn["answered"]
            saying = []
            if asked:
                saying.append(f"{answered} of {plural(asked, 'question')} answered")
            if turn["others"]:
                saying.append(f"{plural(len(turn['others']), 'instruction')} saved")
            text = (", ".join(saying) or "Nothing new from you") + ". " + (
                "Unanswered questions take the default shown. " if asked > answered else "") \
                + "Nothing runs until you press Start."
        else:
            text = f"{label}: {detail}" if detail else label
        button = f"Start {lid}"
        if key == "running":  # what is saved now reaches the next run, not this one
            saved = turn["answered"] + len(turn["others"])
            text = f"Running now ({detail})." + (
                f" {plural(saved, 'thing')} you saved will go to its next run." if saved else "")
            text += (" It runs again as soon as this run ends." if again else
                     " To run it again as soon as this one ends, press the button.")
            button, can_start = f"Run {lid} again after this", can_start and not again
        out.append(f"<div class=bar><div class=bar-in><span>{esc(text)}</span>"
                   + (form(program, "start", button, lid) if can_start else "")
                   + "</div></div>")
    return page(f"{lid} · {line.get('name', '')}", "\n".join(out) + LIVE)


def doc_page(program: Program, rel: str, lines_using: list[str], m: Marks | None = None) -> str:
    back = " · ".join(f"<a href='../{'../' * rel.count('/')}lines/{esc(lid)}.html'>{esc(lid)}</a>"
                      for lid in lines_using)
    here = m.at("../" * (rel.count("/") + 1)) if m else None
    body = (f"<p class=meta>{back}</p><h1>{esc(rel)}</h1>"
            f"<div class=doc>{render_file(program.repo / rel, here)}</div>")
    return page(rel, body)


def write_program_pages(folder: Path, conn: sqlite3.Connection, program: Program,
                        notes: list[str], only: set[str] | None = None) -> None:
    """A page per line, and a page per document lines keep. With ``only``,
    just those lines' pages: what an action from the dashboard changed, drawn
    at once; everything else waits for the service's next look."""
    records, _ = load_ledger(program, history=False, validate=False)
    lines = fold_lines(records.get("lines.jsonl", []))
    sessions, reviews = line_documents_by_kind(program)
    base = folder / program.name
    used: dict[str, list[str]] = {}
    terms = program_terms(records)
    m = Marks(program, lines, terms, "../", records)
    base.mkdir(parents=True, exist_ok=True)
    if only is None:
        write_record_pages(base, program, records, m)
        (base / "terms.html").write_text(terms_page(program, terms, m))
    open_jobs = [j for j in cluster.load_jobs(program) if not j.get("ended_at")]
    states = {lid: line_state(conn, program, lid, line, (sessions.get(lid) or [None])[-1],
                              [j for j in open_jobs if j.get("line_id") == lid], notes)
              for lid, line in lines.items()}
    for lid, line in lines.items():
        if only is not None and lid not in only:
            continue
        target = base / "lines" / f"{lid}.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(line_page(conn, program, lid, line, sessions.get(lid, []),
                                    reviews.get(lid, []), notes, lines, m, states))
        if only is not None:
            continue
        write_pins(base, program, lid, line, m)
        kept = [rel for rel, _ in line_documents(program, lid, line)]
        kept += [rel for rel, _ in sessions.get(lid, []) + reviews.get(lid, [])]
        for rel in kept:
            if is_repo_file(program, rel):
                used.setdefault(rel, []).append(lid)
    for rel, lids in used.items():
        target = base / "docs" / f"{rel}.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(doc_page(program, rel, sorted(set(lids)), m))


def write(state: Path, conn: sqlite3.Connection, programs: list[Program],
          looks: dict[str, list[str]], errors: dict[str, list[str]],
          only: dict[str, set[str]] | None = None) -> Path:
    """Write the dashboard and each program's map; return the page's path.
    With ``only`` (program -> lines), just the home page and those lines'
    pages: what an action changed, without redrawing everything else."""
    folder = state / "dashboard"
    folder.mkdir(parents=True, exist_ok=True)
    sections = []
    for program in programs:
        if only is None:
            mapview.write(program, folder / program.name / "map.html", 14, history=False)
        write_program_pages(folder, conn, program, looks.get(program.name, []),
                            None if only is None else only.get(program.name, set()))
        sections.append(program_section(conn, program, looks.get(program.name, [])))
    for name, lines in errors.items():
        sections.append(f"<h2>{esc(name)}</h2><div class=needs><div class='card bad'>"
                        f"<b>The last look failed</b> (tried again at the next):"
                        f"<pre>{esc(chr(10).join(lines))}</pre></div></div>")
    text = page("RoboRobo service",
                "<h1>RoboRobo service</h1>"
                f"<p class=meta>Last look {datetime.now(ZoneInfo(programs[0].timezone) if programs else None):%b %-d, %H:%M %Z}. "
                "This page refreshes every minute. Each line's page has its story, its questions "
                "for you and its Start button; <span class=new>new</span> marks lines that "
                "changed since you last opened theirs.</p>" + "\n".join(sections),
                refresh=True)
    path = folder / "index.html"
    path.write_text(text)
    return path


class QuietHandler(SimpleHTTPRequestHandler):
    """No line in the service's log for every page view."""

    def log_message(self, format, *args):  # noqa: A002 (the base class's name)
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")  # always the latest look
        super().end_headers()

    def do_POST(self):  # noqa: N802 (the base class's name)
        """One action from a form on the page (roborobo.actions)."""
        if self.path != "/action":
            return self.send_error(404)
        length = int(self.headers.get("Content-Length", 0))
        if length > 100_000:
            return self.send_error(413)
        sent = parse_qs(self.rfile.read(length).decode(), keep_blank_values=True)
        fields = {key: values[0] for key, values in sent.items()}
        try:
            said, code = actions.perform(self.state, self.repos, fields), 200
        except actions.Refused as refused:
            said, code = f"Not done: {refused}", 403
        if code == 200:
            # Show it at once: redraw what it touched, then go back to where the form was.
            opened = re.match(r"(L\d{4}) ", said) if fields.get("action") == "branch" else None
            touched = {fields.get("line", "")} | ({opened[1]} if opened else set())
            rerender(self.state, self.repos, {fields.get("program", ""): touched - {""}})
            back = urlsplit(self.headers.get("Referer", "")).path or "/index.html"
            if opened:  # go to the line just opened
                back = f"/{quote(fields.get('program', ''))}/lines/{opened[1]}.html"
            self.send_response(303)
            anchor = fields.get("anchor", "")
            mark = f"#{anchor}" if re.fullmatch(r"[\w-]+", anchor) else ""
            self.send_header("Location", f"{back}?{urlencode({'said': said})}{mark}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        forget = ("<p><a href='#' onclick=\"try{localStorage.removeItem('roborobo:token')}"
                  "catch(e){};this.textContent='Forgotten.';return false\">Forget the token in "
                  "this browser</a></p>") if code == 403 else ""
        body = page("RoboRobo service", f"<h1>{esc(said)}</h1><p class=meta>The dashboard shows "
                    "it after the service's next look.</p><p><a href='/index.html'>← back</a></p>"
                    + forget).encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def rerender(state: Path, repos: list[Path], only: dict[str, set[str]] | None = None) -> None:
    """Redraw the dashboard now (after an action), with the notes of the
    service's last look: the home page and the lines the action touched."""
    from roborobo import config, service
    saved = state / "looks.json"
    last = json.loads(saved.read_text()) if saved.exists() else {"looks": {}, "errors": {}}
    conn = service.connect(state / "service.db")
    try:
        write(state, conn, [config.load(repo) for repo in repos], last["looks"], last["errors"],
              only)
    finally:
        conn.close()


def serve_http(state: Path, host: str, port: int, repos: list[Path] = ()) -> ThreadingHTTPServer:
    """Serve the dashboard folder in a background thread, and carry out the
    scientist's actions from it."""
    folder = state / "dashboard"
    folder.mkdir(parents=True, exist_ok=True)
    QuietHandler.state, QuietHandler.repos = state, list(repos)
    handler = partial(QuietHandler, directory=str(folder))
    server = ThreadingHTTPServer((host, port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
