"""The data contract every stage speaks.

A Finding is the only thing that flows between stages. Rules produce them,
the model proposes them, guards validate them, a human decides on them.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

SEVERITIES = ("critical", "high", "medium", "low")
CATEGORIES = (
    "correctness",
    "error-handling",
    "security",
    "data-integrity",
    "testing",
    "maintainability",
)
# proposed  -> came from the model, not yet checked for substance
# verified  -> deterministic rule hit, or model finding upheld by the verifier
# accepted / edited / rejected -> a human decided
STATUSES = ("proposed", "verified", "accepted", "edited", "rejected")

REQUIRED_FIELDS = ("file", "line", "severity", "category", "title", "rationale", "evidence")
MAX_TEXT = 1200


class ContractError(ValueError):
    """A payload does not satisfy the Finding contract."""


@dataclass
class Finding:
    file: str
    line: int
    severity: str
    category: str
    title: str
    rationale: str
    evidence: str  # verbatim text of the diff line the finding points at
    source: str  # "rule:<rule-id>" or "llm"
    status: str = "proposed"
    suggestion: str = ""
    note: str = ""  # guard / verifier / reviewer annotations
    id: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def severity_rank(self) -> int:
        return SEVERITIES.index(self.severity)


def finding_from_untrusted(payload: object, *, source: str) -> Finding:
    """Build a Finding from model output. Raises ContractError on any deviation."""
    if not isinstance(payload, dict):
        raise ContractError("finding is not an object")
    missing = [k for k in REQUIRED_FIELDS if k not in payload]
    if missing:
        raise ContractError(f"missing fields: {', '.join(missing)}")

    line = payload["line"]
    if isinstance(line, bool) or not isinstance(line, int) or line < 1:
        raise ContractError("line must be a positive integer")

    texts = {}
    for key in ("file", "severity", "category", "title", "rationale", "evidence"):
        value = payload[key]
        if not isinstance(value, str) or not value.strip():
            raise ContractError(f"{key} must be a non-empty string")
        if len(value) > MAX_TEXT:
            raise ContractError(f"{key} is too long")
        texts[key] = value.strip()

    if texts["severity"] not in SEVERITIES:
        raise ContractError(f"unknown severity {texts['severity']!r}")
    if texts["category"] not in CATEGORIES:
        raise ContractError(f"unknown category {texts['category']!r}")

    suggestion = payload.get("suggestion", "")
    if not isinstance(suggestion, str) or len(suggestion) > MAX_TEXT:
        raise ContractError("suggestion must be a string of reasonable length")

    return Finding(line=line, source=source, suggestion=suggestion.strip(), **texts)


@dataclass
class Dropped:
    """A model finding that did not survive a guard, kept for the audit trail."""

    reason: str
    stage: str  # "contract" | "anchor" | "duplicate" | "cap" | "verifier"
    payload: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)
