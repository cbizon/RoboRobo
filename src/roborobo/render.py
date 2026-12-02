"""Rendering the template into a program repository."""

from __future__ import annotations

import json
import re
from pathlib import Path

from roborobo import ROOT, TEMPLATE
from roborobo.config import APPROVALS, CONFIG, RETIRED, SEEDED, TEMPLATE_OWNED, Program

PLACEHOLDER = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")


def fill(text: str, values: dict[str, str], source: str) -> str:
    unknown = sorted({m.group(1) for m in PLACEHOLDER.finditer(text)} - values.keys())
    if unknown:
        raise KeyError(f"{source}: no value for {', '.join(unknown)}")
    return PLACEHOLDER.sub(lambda m: values[m.group(1)], text)


def settings(program: Program) -> str:
    """Claude Code permissions for unattended sessions.

    Scheduled runs stall on any permission prompt until someone answers it,
    so ordinary work is allowed outright: shell commands, edits, reads and
    web lookups, in the repository, the data folder, and RoboRobo (for the
    schemas).  Protection comes from deny rules, which hold in every
    permission mode: the agent's file tools can't touch files it doesn't
    own, and it can't push, tag, rewrite history, or approve.  A shell
    command can still write anywhere; `program check` and the checker are
    what catch that."""
    protected = [*program.human_only, APPROVALS,
                 *(p for p in TEMPLATE_OWNED if p != ".claude/settings.json")]
    # Edit rules cover every file-editing tool; Write rules no longer match.
    deny = [f"Edit({path})" for path in protected]
    deny += ["Edit(.claude/**)",
             "Bash(git push:*)", "Bash(git tag:*)", "Bash(git commit --amend:*)",
             "Bash(git rebase:*)", "Bash(git reset --hard:*)",
             "Bash(program approve:*)", "Bash(uv run program approve:*)",
             "Bash(uv run --project * program approve *)", "Bash(uv run --project * program approve)",
             "Bash(program apply:*)", "Bash(uv run program apply:*)",
             "Bash(uv run --project * program apply *)", "Bash(uv run --project * program apply)"]
    allow = ["Bash", "Edit", "Write", "Read", "Glob", "Grep", "WebSearch", "WebFetch"]
    extra = [str(Path(program.data_dir).expanduser().resolve()), str(ROOT)]
    return json.dumps({"permissions": {"allow": allow, "deny": deny,
                                       "additionalDirectories": extra}},
                      indent=2) + "\n"


def rendered(program: Program, path: str) -> str:
    """The text a template-owned or seeded file should have."""
    if path == ".claude/settings.json":
        return settings(program)
    source = TEMPLATE / path
    return fill(source.read_text(), program.values(ROOT), str(source))


def pending(program: Program) -> dict[str, tuple[str | None, str]]:
    """Template-owned files a sync would change: path -> (text now, text to be)."""
    out = {}
    for path in TEMPLATE_OWNED:
        target = program.repo / path
        old = target.read_text() if target.exists() else None
        new = rendered(program, path)
        if old != new:
            out[path] = (old, new)
    return out


def write_template_owned(program: Program) -> list[str]:
    """Render every template-owned file; return those that changed."""
    changed = []
    for path in TEMPLATE_OWNED:
        target = program.repo / path
        text = rendered(program, path)
        if not target.exists() or target.read_text() != text:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
            changed.append(path)
    return changed


def write_missing_seeded(program: Program) -> list[str]:
    """Create seeded files that don't exist yet; never overwrite one."""
    created = []
    for path in SEEDED:
        target = program.repo / path
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(rendered(program, path))
            created.append(path)
    return created


def remove_retired(program: Program) -> list[str]:
    """Delete files RoboRobo used to render and no longer does."""
    removed = []
    for path in RETIRED:
        target = program.repo / path
        if target.exists():
            target.unlink()
            removed.append(path)
    return removed


def template_drift(program: Program) -> list[str]:
    """Template-owned files that differ from their rendering, and retired
    ones still present."""
    return [path for path in TEMPLATE_OWNED
            if not (program.repo / path).exists()
            or (program.repo / path).read_text() != rendered(program, path)] + \
        [path for path in RETIRED if (program.repo / path).exists()]


__all__ = ["CONFIG", "fill", "pending", "remove_retired", "rendered", "settings", "template_drift",
           "write_missing_seeded", "write_template_owned"]
