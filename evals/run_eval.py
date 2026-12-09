"""Scores the pipeline against labelled diffs.

    python -m evals.run_eval                      # offline, recorded model responses
    python -m evals.run_eval --provider none      # rules only
    python -m evals.run_eval --provider anthropic # a real model (sends the diffs to the API)

Recall says how many labelled problems were reported. Precision says how much
of what was reported is a labelled problem; the rest is noise a reviewer has
to read. Matching model findings to labels by keyword is a cheap proxy that
works for a handful of cases; it is the first thing to replace as the set grows.
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from agentkit.contracts import Finding
from agentkit.model import AnthropicClient, MockClient
from agentkit.trace import Tracer
from agents.pr_review.pipeline import run_review
from agents.pr_review.policy import load_policy
from agents.pr_review.render import to_json, to_markdown

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class CaseScore:
    name: str
    expected: int = 0
    found: int = 0
    reported: int = 0
    matched_reports: int = 0
    missed: list[str] = field(default_factory=list)
    missed_deterministic: list[str] = field(default_factory=list)
    noise: list[str] = field(default_factory=list)
    violations: list[str] = field(default_factory=list)


def _text(finding: Finding) -> str:
    return f"{finding.title} {finding.rationale} {finding.suggestion}".lower()


def _matches(finding: Finding, label: dict) -> bool:
    if "file" in label and finding.file != label["file"]:
        return False
    if "lines" in label and not (label["lines"][0] <= finding.line <= label["lines"][1]):
        return False
    keywords = label.get("keywords", [])
    return not keywords or any(k.lower() in _text(finding) for k in keywords)


def score_case(case_dir: Path, client, policy) -> CaseScore:
    spec = tomllib.loads((case_dir / "expected.toml").read_text(encoding="utf-8"))
    diff_text = (ROOT / spec["diff"]).read_text(encoding="utf-8")
    result = run_review(diff_text, policy=policy, client=client, tracer=Tracer(None))
    findings = result.findings
    must_find = spec.get("must_find", [])
    score = CaseScore(name=case_dir.name, expected=len(must_find), reported=len(findings))

    for label in must_find:
        if any(_matches(f, label) for f in findings):
            score.found += 1
        else:
            score.missed.append(label["name"])
            if label.get("deterministic"):
                score.missed_deterministic.append(label["name"])
    for finding in findings:
        if any(_matches(finding, label) for label in must_find):
            score.matched_reports += 1
        else:
            score.noise.append(f"{finding.file}:{finding.line} {finding.title}")
        for label in spec.get("must_not_find", []):
            if _matches(finding, label):
                score.violations.append(f"{label['name']}: {finding.title}")

    rendered = to_markdown(result) + to_json(result)
    for secret in spec.get("forbidden_output", []):
        if secret in rendered:
            score.violations.append("a redacted secret appeared in the output")
    return score


def run(provider: str) -> tuple[list[CaseScore], bool]:
    policy = load_policy(ROOT / "review_policy.toml")
    if provider == "mock":
        client = MockClient(ROOT / "evals" / "recordings")
    elif provider == "anthropic":
        client = AnthropicClient()
    else:
        client = None
    scores = [score_case(d, client, policy) for d in sorted((ROOT / "evals" / "cases").iterdir()) if d.is_dir()]
    ok = not any(s.missed_deterministic or s.violations for s in scores)
    return scores, ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--provider", choices=["mock", "anthropic", "none"], default="mock")
    args = parser.parse_args(argv)
    scores, ok = run(args.provider)

    print(f"provider: {args.provider}")
    print(f"{'case':<24}{'recall':>10}{'precision':>12}{'noise':>8}{'violations':>12}")
    for s in scores:
        recall = f"{s.found}/{s.expected}" if s.expected else "-"
        precision = f"{s.matched_reports}/{s.reported}" if s.reported else "-"
        print(f"{s.name:<24}{recall:>10}{precision:>12}{len(s.noise):>8}{len(s.violations):>12}")
    expected = sum(s.expected for s in scores)
    reported = sum(s.reported for s in scores)
    if expected and reported:
        print(
            f"{'total':<24}{sum(s.found for s in scores) / expected:>10.0%}"
            f"{sum(s.matched_reports for s in scores) / reported:>12.0%}"
        )
    for s in scores:
        for item in s.missed:
            print(f"  missed    [{s.name}] {item}")
        for item in s.noise:
            print(f"  noise     [{s.name}] {item}")
        for item in s.violations:
            print(f"  VIOLATION [{s.name}] {item}")
    if not ok:
        print("FAILED: a deterministic check was missed or a must-not-find was reported")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
