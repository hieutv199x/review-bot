"""Scores the pipeline against labelled diffs.

    python -m evals.run_eval                      # offline, recorded model responses
    python -m evals.run_eval --provider none      # rules only
    python -m evals.run_eval --provider anthropic # Claude (sends the diffs to the API)
    python -m evals.run_eval --provider vercel --model deepseek/deepseek-v4-pro
    python -m evals.run_eval --case click_pr_3866 --details   # one case, with reasoning
    python -m evals.run_eval --write-outputs      # refresh the committed output.md of every case
    python -m evals.run_eval --provider claude-cli --save-outputs   # keep a live run as output.claude-cli.md

Recall says how many required problems were reported. Precision says how much
of what was reported is useful: a required problem, or one labelled "acceptable"
(valid, but not something every reviewer must catch). The rest is noise a
reviewer has to read. A run fails only on a missed deterministic check or an
explicit must-not-find, which is reserved for invented findings. Matching model findings to labels by keyword is a cheap proxy that
works for a handful of cases; it is the first thing to replace as the set grows.
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from agentkit.contracts import Finding
from agentkit.gateway import PROVIDERS, create_client, default_provider, load_env_file, resolve_model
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
    extra_valid: list[str] = field(default_factory=list)
    noise: list[str] = field(default_factory=list)
    details: dict[str, str] = field(default_factory=dict)
    degraded: str = ""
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


def score_case(case_dir: Path, client, policy, save_as: str | None = None) -> CaseScore:
    spec = tomllib.loads((case_dir / "expected.toml").read_text(encoding="utf-8"))
    diff_text = (ROOT / spec["diff"]).read_text(encoding="utf-8")
    result = run_review(diff_text, policy=policy, client=client, tracer=Tracer(None))
    findings = result.findings
    must_find = spec.get("must_find", [])
    score = CaseScore(name=case_dir.name, expected=len(must_find), reported=len(findings), degraded=result.degraded)

    for label in must_find:
        if any(_matches(f, label) for f in findings):
            score.found += 1
        else:
            score.missed.append(label["name"])
            if label.get("deterministic"):
                score.missed_deterministic.append(label["name"])
    for finding in findings:
        where = f"{finding.file}:{finding.line} {finding.title}"
        score.details[where] = (
            f"{finding.severity}, {finding.source}, {finding.status}\n"
            f"      code: {finding.evidence}\n      why:  {finding.rationale}"
        )
        if any(_matches(finding, label) for label in must_find):
            score.matched_reports += 1
        elif any(_matches(finding, label) for label in spec.get("acceptable", [])):
            score.extra_valid.append(where)
        else:
            score.noise.append(where)
        for label in spec.get("must_not_find", []):
            if _matches(finding, label):
                score.violations.append(f"{label['name']}: {finding.title}")

    rendered = to_markdown(result) + to_json(result)
    if save_as:
        # The review exactly as this run produced it, next to the mock snapshot (output.md).
        (case_dir / save_as).write_text(_stable(to_markdown(result)), encoding="utf-8")
    for secret in spec.get("forbidden_output", []):
        if secret in rendered:
            score.violations.append("a redacted secret appeared in the output")
    return score


def _stable(markdown: str) -> str:
    return re.sub(r"run `[^`]+`", "run `snapshot`", markdown)


def _client(provider: str, model: str | None = None):
    return create_client(provider, model, recordings_dir=ROOT / "evals" / "recordings")


def case_dirs() -> list[Path]:
    return [d for d in sorted((ROOT / "evals" / "cases").iterdir()) if d.is_dir()]


def render_case(case_dir: Path, provider: str = "mock") -> str:
    """The review a case produces, with the run id fixed so it can be committed and compared."""
    spec = tomllib.loads((case_dir / "expected.toml").read_text(encoding="utf-8"))
    diff_text = (ROOT / spec["diff"]).read_text(encoding="utf-8")
    policy = load_policy(ROOT / "review_policy.toml")
    result = run_review(diff_text, policy=policy, client=_client(provider), tracer=Tracer(None))
    return _stable(to_markdown(result))


def run(
    provider: str, model: str | None = None, only: list[str] | None = None, save_as: str | None = None
) -> tuple[list[CaseScore], bool]:
    policy = load_policy(ROOT / "review_policy.toml")
    client = _client(provider, model)
    scores = [score_case(d, client, policy, save_as) for d in case_dirs() if not only or d.name in only]
    ok = not any(s.missed_deterministic or s.violations for s in scores)
    return scores, ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--provider", choices=list(PROVIDERS), default=None, help="default: $REVIEWBOT_PROVIDER, else mock")
    parser.add_argument("--model", default=None, help="model id for the provider (default: $REVIEWBOT_MODEL)")
    parser.add_argument("--case", action="append", help="run only this case (repeatable)")
    parser.add_argument("--details", action="store_true", help="print the code and reasoning of extra and noise findings")
    parser.add_argument(
        "--write-outputs", action="store_true", help="rewrite each case's output.md from the mock provider"
    )
    parser.add_argument(
        "--save-outputs",
        action="store_true",
        help="also save each case's review from this run as output.<provider>.md (for live providers)",
    )
    load_env_file(ROOT / ".env")
    args = parser.parse_args(argv)
    provider = args.provider or default_provider()
    if args.write_outputs:
        for case_dir in case_dirs():
            (case_dir / "output.md").write_text(render_case(case_dir), encoding="utf-8")
            print(f"wrote {case_dir.relative_to(ROOT)}/output.md")
        return 0
    known = [d.name for d in case_dirs()]
    unknown = [name for name in args.case or [] if name not in known]
    if unknown:
        print(f"unknown case(s): {', '.join(unknown)}. Available: {', '.join(known)}", file=sys.stderr)
        return 2
    if args.save_outputs and provider == "mock":
        print("--save-outputs is for live providers; use --write-outputs for the mock snapshot", file=sys.stderr)
        return 2
    scores, ok = run(provider, args.model, args.case, f"output.{provider}.md" if args.save_outputs else None)

    model = resolve_model(provider, args.model)
    print(f"provider: {provider}" + (f"  model: {model}" if model else ""))
    print(f"{'case':<24}{'recall':>10}{'precision':>12}{'extra':>8}{'noise':>8}{'violations':>12}")
    for s in scores:
        recall = f"{s.found}/{s.expected}" if s.expected else "-"
        useful = s.matched_reports + len(s.extra_valid)
        precision = f"{useful}/{s.reported}" if s.reported else "-"
        print(
            f"{s.name:<24}{recall:>10}{precision:>12}{len(s.extra_valid):>8}{len(s.noise):>8}{len(s.violations):>12}"
        )
    expected = sum(s.expected for s in scores)
    reported = sum(s.reported for s in scores)
    if expected and reported:
        useful = sum(s.matched_reports + len(s.extra_valid) for s in scores)
        found = sum(s.found for s in scores)
        print(
            f"{'total':<24}{f'{found}/{expected}':>10}{f'{useful}/{reported}':>12}"
            f"{sum(len(s.extra_valid) for s in scores):>8}{sum(len(s.noise) for s in scores):>8}"
        )
    for s in scores:
        for item in s.missed:
            print(f"  missed    [{s.name}] {item}")
        if s.degraded:
            print(f"  degraded  [{s.name}] {s.degraded}")
        for item in s.extra_valid:
            print(f"  extra     [{s.name}] {item}")
            if args.details:
                print(f"      {s.details[item]}")
        for item in s.noise:
            print(f"  noise     [{s.name}] {item}")
            if args.details:
                print(f"      {s.details[item]}")
        for item in s.violations:
            print(f"  VIOLATION [{s.name}] {item}")
    if not ok:
        print("FAILED: a deterministic check was missed or a must-not-find was reported")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
