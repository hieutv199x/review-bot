"""A deterministic summary of how much attention this change needs.

It is computed from findings and path tiers by fixed rules, so a reviewer can
see exactly why a PR was flagged. The agent never recommends approval: the
lowest thing it can say is that it found nothing, which is not the same.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from agentkit.contracts import Finding

from .diff_parser import ParsedDiff
from .policy import Policy


@dataclass
class RiskSummary:
    level: str  # high | medium | low
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def summarise(diff: ParsedDiff, policy: Policy, findings: list[Finding], degraded: str) -> RiskSummary:
    reasons: list[str] = []
    high_paths = [f.path for f in diff.files if policy.tier(f.path) == "high"]
    severities = [f.severity for f in findings]
    serious = [s for s in severities if s in ("critical", "high")]

    level = "low"
    if serious:
        level = "high"
        reasons.append(f"{len(serious)} finding(s) of high or critical severity")
    elif "medium" in severities:
        level = "medium"
        reasons.append("medium-severity findings")
    if high_paths:
        reasons.append("touches high-risk path(s): " + ", ".join(high_paths))
        if findings and level != "high":
            level = "high"
        elif level == "low":
            level = "medium"
    if degraded:
        reasons.append(f"semantic review did not run ({degraded}); only rule-based checks were applied")
        if level == "low":
            level = "medium"
    if diff.warnings:
        reasons.append("the diff was malformed; line numbers are best-effort")
    if not reasons:
        reasons.append("no findings and no high-risk paths; this is not an approval")
    return RiskSummary(level=level, reasons=reasons)
