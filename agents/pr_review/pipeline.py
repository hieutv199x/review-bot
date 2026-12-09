"""The review pipeline: fixed stages in a fixed order, with the model in two of them.

    ingest -> rules -> finder (AI) -> guard -> verifier (AI) -> risk summary

Control flow is code, not a model decision. If the model stage fails, the
review degrades to rule-based findings and says so loudly.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from agentkit.contracts import Dropped, Finding
from agentkit.guard import GuardError, check_findings, parse_json_object
from agentkit.gateway import ModelClient, ModelError
from agentkit.trace import Tracer

from . import finder, verifier
from .anchoring import make_anchor, make_duplicate_check
from .diff_parser import parse_diff
from .ingest import check_size, fingerprint, redact_secrets
from .policy import Policy
from .risk import RiskSummary, summarise
from .rules import run_rules

RETRY_NOTE = (
    "Your previous answer could not be used: {problem}. "
    "Respond again with only the JSON object described in the instructions."
)


@dataclass
class ReviewResult:
    run_id: str
    model: str
    degraded: str  # empty when the model stages ran; otherwise why they did not
    findings: list[Finding]
    dropped: list[Dropped]
    risk: RiskSummary
    warnings: list[str] = field(default_factory=list)
    redactions: int = 0
    human_reviewed: bool = False
    knowledge: str = "kb-none"  # fingerprint of the review knowledge this run used
    skills: list[str] = field(default_factory=list)  # guidance shown to the model, as id@version

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "model": self.model,
            "knowledge": self.knowledge,
            "skills": self.skills,
            "degraded": self.degraded,
            "human_reviewed": self.human_reviewed,
            "risk": self.risk.to_dict(),
            "findings": [f.to_dict() for f in self.findings],
            "dropped": [d.to_dict() for d in self.dropped],
            "warnings": self.warnings,
            "redactions": self.redactions,
        }


def run_review(diff_text: str, *, policy: Policy, client: ModelClient | None, tracer: Tracer) -> ReviewResult:
    # 1. Ingest (deterministic)
    check_size(diff_text, policy.max_diff_bytes)
    safe_text, redactions = redact_secrets(diff_text)
    input_id = fingerprint(safe_text)
    diff = parse_diff(safe_text)
    knowledge = policy.knowledge
    skills = [f"{skill.id}@v{skill.version}" for skill, _ in knowledge.skills_for([f.path for f in diff.files])]
    tracer.event(
        "ingest",
        input_id=input_id,
        knowledge=knowledge.fingerprint,
        skills=skills,
        files=[f.path for f in diff.files],
        redactions=redactions,
        warnings=diff.warnings,
    )

    # 2. Rules (deterministic)
    rule_findings = run_rules(diff, policy)
    tracer.event("rules", findings=[f.to_dict() for f in rule_findings])

    # 3 + 4. Finder (AI) and guard (deterministic), one retry on unusable output
    model_findings: list[Finding] = []
    dropped: list[Dropped] = []
    degraded = ""
    has_recording = getattr(client, "has_recording", None)
    if client is None:
        degraded = "model stage disabled"
    elif has_recording is not None and not has_recording(input_id):
        degraded = "the mock provider has no recorded response for this diff"
    else:
        note = ""
        degraded = "model output failed validation twice"
        for attempt in (1, 2):
            try:
                raw = finder.propose(client, diff, policy, rule_findings, input_id=input_id, note=note)
                model_findings, dropped = check_findings(
                    parse_json_object(raw),
                    source="llm",
                    anchor=make_anchor(diff),
                    duplicate_of=make_duplicate_check(rule_findings, {r.id: r.topic for r in knowledge.rules if r.topic}),
                    max_findings=policy.max_llm_findings,
                )
                tracer.event("finder", attempt=attempt, prompt=finder.PROMPT_VERSION, kept=len(model_findings))
                degraded = ""
                break
            except GuardError as exc:
                tracer.event("finder", attempt=attempt, error=f"unusable output: {exc}")
                note = RETRY_NOTE.format(problem=exc)
            except ModelError as exc:
                tracer.event("finder", attempt=attempt, error=f"model error: {exc}")
                degraded = f"model call failed: {exc}"
                break
    for drop in dropped:
        tracer.event("guard", dropped=drop.to_dict())

    # 5. Verifier (AI): try to refute each model finding
    surviving: list[Finding] = []
    for finding in model_findings:
        verdict, reason = verifier.verify(client, finding, diff, input_id=input_id)  # type: ignore[arg-type]
        tracer.event("verifier", title=finding.title, verdict=verdict, reason=reason)
        if verdict == "refuted":
            dropped.append(Dropped(reason=reason, stage="verifier", payload=finding.to_dict()))
            continue
        if verdict == "upheld":
            finding.status = "verified"
        else:
            finding.note = (finding.note + "; " if finding.note else "") + f"not independently verified: {reason}"
        surviving.append(finding)

    findings = sorted(rule_findings + surviving, key=lambda f: (f.severity_rank, f.file, f.line))
    for number, finding in enumerate(findings, start=1):
        finding.id = f"F{number}"

    # 6. Risk summary (deterministic)
    risk = summarise(diff, policy, findings, degraded)
    result = ReviewResult(
        run_id=tracer.run_id,
        model=client.name if client is not None else "none",
        degraded=degraded,
        findings=findings,
        dropped=dropped,
        risk=risk,
        warnings=diff.warnings,
        redactions=redactions,
        knowledge=knowledge.fingerprint,
        skills=skills if client is not None and not degraded else [],
    )
    tracer.event("result", risk=risk.to_dict(), findings=len(findings), dropped=len(dropped), degraded=degraded)
    return result
