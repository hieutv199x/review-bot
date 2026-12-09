"""Command line entry point.

    python review_bot.py sample_diff.txt                 # same call as the original script
    python review_bot.py sample_diff.txt --interactive   # accept / reject each finding
    python review_bot.py - --format json < change.diff
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from agentkit import human_gate
from agentkit.contracts import SEVERITIES
from agentkit.gateway import PROVIDERS, ModelError, create_client, default_provider, load_env_file
from agentkit.trace import Tracer

from .diff_parser import DiffError
from .pipeline import run_review
from .policy import PolicyError, load_policy
from .render import to_json, to_markdown

REPO_ROOT = Path(__file__).resolve().parents[2]
EXIT_OK, EXIT_FINDINGS, EXIT_USAGE = 0, 1, 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="review_bot.py", description="Review a diff and print findings.")
    parser.add_argument("diff", help="path to a unified diff, or '-' for stdin")
    parser.add_argument(
        "--provider",
        choices=list(PROVIDERS),
        default=None,
        help="where the model stage runs: "
        + "; ".join(f"{p.name} = {p.summary}" for p in PROVIDERS.values())
        + ". Default: $REVIEWBOT_PROVIDER, else mock. anthropic and vercel send the diff off this machine.",
    )
    parser.add_argument("--model", default=None, help="model id for the provider (default: $REVIEWBOT_MODEL)")
    parser.add_argument("--interactive", action="store_true", help="accept, edit or reject each finding")
    parser.add_argument("--format", choices=["md", "json"], default="md")
    parser.add_argument("--policy", default=str(REPO_ROOT / "review_policy.toml"))
    parser.add_argument("--runs-dir", default="runs", help="where traces and decisions are written")
    parser.add_argument("--no-trace", action="store_true", help="do not write a trace file")
    parser.add_argument(
        "--fail-on",
        choices=[*SEVERITIES, "never"],
        default="never",
        help="exit 1 if a finding at or above this severity remains (for CI)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    load_env_file(REPO_ROOT / ".env")
    args = build_parser().parse_args(argv)

    def fail(message: str) -> int:
        print(f"review_bot: {message}", file=sys.stderr)
        return EXIT_USAGE

    if args.interactive and args.diff == "-":
        return fail("--interactive needs the diff in a file, because stdin is used for your answers")
    try:
        if args.diff == "-":
            diff_text = sys.stdin.read()
        else:
            diff_text = Path(args.diff).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return fail(f"cannot read diff: {exc}")

    try:
        policy = load_policy(args.policy)
        client = create_client(
            args.provider or default_provider(), args.model, recordings_dir=REPO_ROOT / "evals" / "recordings"
        )
        tracer = Tracer(None if args.no_trace else args.runs_dir)
        result = run_review(diff_text, policy=policy, client=client, tracer=tracer)
    except (DiffError, PolicyError, ModelError) as exc:
        return fail(str(exc))

    if args.interactive:
        decisions = human_gate.review(result.findings)
        result.human_reviewed = True
        for decision in decisions:
            tracer.event("decision", **decision.to_dict())
        if decisions and not args.no_trace:
            log = Path(args.runs_dir) / "decisions.jsonl"
            with open(log, "a", encoding="utf-8") as handle:
                for decision in decisions:
                    handle.write(json.dumps({"run_id": result.run_id, **decision.to_dict()}) + "\n")
        print()

    print(to_json(result) if args.format == "json" else to_markdown(result), end="")

    if args.fail_on != "never":
        threshold = SEVERITIES.index(args.fail_on)
        if any(f.status != "rejected" and f.severity_rank <= threshold for f in result.findings):
            return EXIT_FINDINGS
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
