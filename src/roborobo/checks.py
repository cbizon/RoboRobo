"""Everything `program check` checks, as one function the night runner can
call between lines."""

from __future__ import annotations

from roborobo import artifacts, render
from roborobo.approvals import verify
from roborobo.config import Program
from roborobo.records import budgets, documents, ledger_consistency, load_ledger, unissued_ids


def check_program(program: Program, remote: str = "origin") -> tuple[list[str], list[str]]:
    """Problems (any one fails the check) and notes to show alongside.

    Only what would corrupt the record or go around the scientist fails it:
    their files and approval, a ledger rewritten or unreadable, ids that
    collide, references to nothing, records missing what the code or the
    preregistration needs. The rest are notes, some marked "warning:": worth
    tidying, never a reason to keep a run's work out of main. Rules that
    stopped lines over form (a three-letter alternative, a blocker kind not
    on a list) cost more than they caught."""
    problems: list[str] = []
    notes: list[str] = []

    notes += [f"warning: {path} differs from RoboRobo's template (run `program sync`)"
              for path in render.template_drift(program)]
    human, facts = verify(program, remote)
    problems += human
    if facts:
        notes.append(f"latest approval: {facts['latest_approval']}")
        if facts["approvals_last_day"]:
            notes.append("approvals in the last day (check these were yours): "
                         + ", ".join(facts["approvals_last_day"]))

    records, ledger_problems = load_ledger(program)
    problems += ledger_problems + ledger_consistency(records) + unissued_ids(program)
    _, summary_problems = documents(program, "sessions", "session-summary.schema.json")
    _, review_problems = documents(program, "reviews", "review.schema.json")
    problems += summary_problems + review_problems
    artifact_problems, artifact_notes = artifacts.check(program,
                                                       records.get("artifacts.jsonl", []))
    problems += artifact_problems
    notes += artifact_notes
    budget_problems, budget_report, over = budgets(program, records)
    problems += budget_problems
    notes += [f"budget {line}" for line in budget_report]
    notes += [f"warning: {line}; `program submit` refuses new jobs until the scientist "
              "raises the limit" for line in over]
    return problems, notes
