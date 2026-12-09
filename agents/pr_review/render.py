"""Turns a ReviewResult into the comment a reviewer reads."""

from __future__ import annotations

import json
from collections import Counter

from .pipeline import ReviewResult

STATUS_LABEL = {
    "proposed": "unverified",
    "verified": "verified",
    "accepted": "accepted by reviewer",
    "edited": "edited by reviewer",
}


def to_json(result: ReviewResult) -> str:
    return json.dumps(result.to_dict(), indent=2, ensure_ascii=False)


def to_markdown(result: ReviewResult) -> str:
    shown = [f for f in result.findings if f.status != "rejected"]
    rejected = len(result.findings) - len(shown)
    out: list[str] = []

    out.append("## Automated review")
    out.append("")
    if result.human_reviewed:
        out.append("Reviewed by a human: findings below were accepted or left open; rejected ones are removed.")
    else:
        out.append("**Draft. No human has reviewed these findings yet.** This is input to a review, not a review.")
    out.append("")
    if result.degraded:
        out.append(
            f"> **Reduced coverage:** {result.degraded}. Only rule-based checks ran; "
            "problems that need reasoning about behaviour were not looked for."
        )
        out.append("")
    out.append(f"**Attention needed: {result.risk.level.upper()}**")
    for reason in result.risk.reasons:
        out.append(f"- {reason}")
    out.append("")

    if not shown:
        out.append("No findings. That means nothing was detected, not that the change is correct.")
        out.append("")
    for finding in shown:
        origin = finding.source.replace("rule:", "rule `") + ("`" if finding.source.startswith("rule:") else "")
        label = STATUS_LABEL.get(finding.status, finding.status)
        out.append(f"### {finding.id} · {finding.severity.upper()} · {finding.title}")
        out.append(f"`{finding.file}:{finding.line}` · {finding.category} · from {origin} · {label}")
        out.append("")
        out.append("```")
        out.append(finding.evidence)
        out.append("```")
        out.append(finding.rationale)
        if finding.suggestion:
            out.append("")
            out.append(f"Suggestion: {finding.suggestion}")
        if finding.note:
            out.append("")
            out.append(f"Note: {finding.note}")
        out.append("")

    out.append("---")
    stages = Counter(d.stage for d in result.dropped)
    labels = {
        "contract": "malformed",
        "anchor": "pointing at code that is not in the diff",
        "duplicate": "duplicating a rule finding",
        "cap": "over the findings limit",
        "verifier": "refuted on a second look",
    }
    if result.dropped:
        detail = ", ".join(f"{count} {labels.get(stage, stage)}" for stage, count in stages.items())
        out.append(f"Model findings withheld: {len(result.dropped)} ({detail}). They are in the run trace.")
    if rejected:
        out.append(f"Rejected by the reviewer: {rejected}.")
    if result.redactions:
        out.append(f"Secrets redacted before analysis: {result.redactions}.")
    for warning in result.warnings:
        out.append(f"Diff warning: {warning}")
    used = f" (guidance used: {', '.join(result.skills)})" if result.skills else ""
    out.append(f"Review knowledge: `{result.knowledge}`{used}")
    out.append(f"Model: {result.model} · run `{result.run_id}`")
    return "\n".join(out) + "\n"
