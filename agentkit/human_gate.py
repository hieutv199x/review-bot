"""The human decision point. An agent proposes; a person accepts, edits or rejects.

Decisions are returned as data so they can be logged: over time the accept
rate per rule and per model is the most honest quality metric available.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Callable

from .contracts import Finding


@dataclass
class Decision:
    finding_id: str
    source: str
    action: str  # accepted | edited | rejected | skipped
    note: str
    at: str

    def to_dict(self) -> dict:
        return asdict(self)


def review(
    findings: list[Finding],
    *,
    ask: Callable[[str], str] | None = None,
    show: Callable[[str], None] = print,
) -> list[Decision]:
    ask = ask or input  # resolved at call time so callers and tests can substitute it
    decisions: list[Decision] = []

    def record(finding: Finding, action: str, note: str = "") -> None:
        decisions.append(
            Decision(finding.id, finding.source, action, note, time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        )

    for position, finding in enumerate(findings, start=1):
        show("")
        show(f"[{position}/{len(findings)}] {finding.id} {finding.severity.upper()} {finding.title}")
        show(f"  {finding.file}:{finding.line}  ({finding.source}, {finding.status})")
        show(f"  > {finding.evidence}")
        show(f"  {finding.rationale}")
        if finding.note:
            show(f"  note: {finding.note}")
        try:
            while True:
                answer = ask("  [a]ccept  [r]eject  [e]dit  [s]kip  [q]uit > ").strip().lower()
                if answer in ("a", "r", "e", "s", "q"):
                    break
                show("  please answer a, r, e, s or q")
            if answer == "q":
                break
            if answer == "a":
                finding.status = "accepted"
                record(finding, "accepted")
            elif answer == "r":
                reason = ask("  reason (optional) > ").strip()
                finding.status = "rejected"
                finding.note = reason
                record(finding, "rejected", reason)
            elif answer == "e":
                text = ask("  new wording (blank keeps the original) > ").strip()
                if text:
                    finding.rationale = text
                finding.status = "edited"
                record(finding, "edited", text)
            else:
                record(finding, "skipped")
        except EOFError:
            break
    return decisions
