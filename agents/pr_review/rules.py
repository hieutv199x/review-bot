"""Deterministic checks.

Anything a machine can verify exactly belongs here, not in a prompt: it is
free, repeatable, and cannot be argued out of its answer. Rules only look at
added lines, so they comment on the change and not on pre-existing code.
"""

from __future__ import annotations

import re
from typing import Callable

from agentkit.contracts import Finding

from .diff_parser import DiffLine, FileDiff, ParsedDiff
from .policy import Policy

BROAD_EXCEPT = re.compile(r"^\s*except(\s+(Exception|BaseException)(\s+as\s+\w+)?)?\s*:\s*(#.*)?$")
MONEY_WORD = re.compile(r"\b\w*(price|total|tax|amount|discount|fee|balance)\w*\b", re.I)
ARITHMETIC = re.compile(r"[^*/]\s[*/]\s|\)\s*[*/]|[*/]\s*\(")
EXACT_MATH = re.compile(r"Decimal|quantize|round\(")
OPEN_FOR_WRITE = re.compile(r"\bopen\(\s*([A-Za-z_][\w.]*)\s*,\s*[\"'][wax]b?\+?[\"']")
WRITE_DELIMITED = re.compile(r"\.write\(\s*[fFrRbB]{0,2}[\"'][^\"']*,[^\"']*")


def _finding(rule_id: str, file: FileDiff, line: DiffLine, **fields: str) -> Finding:
    return Finding(
        file=file.path,
        line=line.new_no or 0,
        evidence=line.text.strip(),
        source=f"rule:{rule_id}",
        status="verified",
        **fields,
    )


def swallowed_exception(diff: ParsedDiff, policy: Policy) -> list[Finding]:
    found = []
    for file in diff.files:
        visible = [ln for ln in file.lines if ln.kind != "-"]
        for index, line in enumerate(visible):
            if line.kind != "+" or not BROAD_EXCEPT.match(line.text):
                continue
            body = next((ln for ln in visible[index + 1 :] if ln.text.strip()), None)
            if body is None or body.text.split("#")[0].strip() not in ("pass", "..."):
                continue
            found.append(
                _finding(
                    "swallowed-exception",
                    file,
                    line,
                    severity="high",
                    category="error-handling",
                    title="Broad exception is caught and discarded",
                    rationale=(
                        "Every error raised in the guarded block is silently dropped, so a "
                        "failure looks the same as success to callers and to operators."
                    ),
                    suggestion="Catch the specific exception you expect, and log or re-raise the rest.",
                )
            )
    return found


def float_money(diff: ParsedDiff, policy: Policy) -> list[Finding]:
    found = []
    for file in diff.files:
        if "money" not in policy.tags(file.path):
            continue
        hits = [
            ln
            for ln in file.added()
            if MONEY_WORD.search(ln.text) and ARITHMETIC.search(ln.text) and not EXACT_MATH.search(ln.text)
        ]
        if hits:
            found.append(
                _finding(
                    "float-money",
                    file,
                    hits[0],
                    severity="medium",
                    category="correctness",
                    title="Money arithmetic without Decimal or explicit rounding",
                    rationale=(
                        f"{len(hits)} added line(s) in a money-tagged path multiply or divide amounts "
                        "with no Decimal or rounding in sight. Binary floats drift by fractions of a cent."
                    ),
                    suggestion="Use Decimal and quantize to the currency's minor unit at a defined point.",
                )
            )
    return found


def unvalidated_file_write(diff: ParsedDiff, policy: Policy) -> list[Finding]:
    found = []
    for file in diff.files:
        for line in file.added():
            match = OPEN_FOR_WRITE.search(line.text)
            if match:
                found.append(
                    _finding(
                        "unvalidated-file-write",
                        file,
                        line,
                        severity="medium",
                        category="security",
                        title=f"File opened for writing at a caller-supplied path ('{match.group(1)}')",
                        rationale=(
                            "The destination comes from a variable and nothing in the change restricts "
                            "it, so a caller can overwrite any file the process can write."
                        ),
                        suggestion="Resolve the path against an allowed directory, or accept a file object.",
                    )
                )
    return found


def manual_csv(diff: ParsedDiff, policy: Policy) -> list[Finding]:
    found = []
    for file in diff.files:
        added = file.added()
        if not any("csv" in ln.text.lower() for ln in added):
            continue
        for line in added:
            if WRITE_DELIMITED.search(line.text):
                found.append(
                    _finding(
                        "manual-csv",
                        file,
                        line,
                        severity="low",
                        category="data-integrity",
                        title="CSV row built by string formatting",
                        rationale=(
                            "Values containing a comma, quote or newline will corrupt the row, and a "
                            "value starting with '=' is executed as a formula by spreadsheet tools."
                        ),
                        suggestion="Use csv.writer, and open the file with newline='' and an explicit encoding.",
                    )
                )
    return found


def hardcoded_secret(diff: ParsedDiff, policy: Policy) -> list[Finding]:
    found = []
    for file in diff.files:
        for line in file.added():
            if "[REDACTED:" in line.text:
                found.append(
                    _finding(
                        "hardcoded-secret",
                        file,
                        line,
                        severity="critical",
                        category="security",
                        title="Credential committed in source",
                        rationale=(
                            "A value that looks like a secret is added in this change. It was redacted "
                            "before review, but it is in the commit and must be treated as leaked."
                        ),
                        suggestion="Rotate the credential and load it from the environment or a secret store.",
                    )
                )
    return found


def missing_tests(diff: ParsedDiff, policy: Policy) -> list[Finding]:
    if any(policy.is_test(file.path) for file in diff.files):
        return []
    sources = [f for f in diff.files if f.path.endswith(".py") and f.added()]
    if not sources:
        return []
    high = any(policy.tier(f.path) == "high" for f in sources)
    first = sources[0]
    return [
        _finding(
            "missing-tests",
            first,
            next((ln for ln in first.added() if ln.text.strip()), first.added()[0]),
            severity="high" if high else "medium",
            category="testing",
            title="Behaviour changes with no test changes in this diff",
            rationale=(
                f"{len(sources)} source file(s) change and no test file is touched"
                + (", in a high-risk path." if high else ".")
                + " The diff alone cannot show whether existing tests cover the new behaviour."
            ),
            suggestion="Add tests for the changed behaviour, or point the reviewer at the ones that cover it.",
        )
    ]


RULES: dict[str, Callable[[ParsedDiff, Policy], list[Finding]]] = {
    "hardcoded-secret": hardcoded_secret,
    "swallowed-exception": swallowed_exception,
    "float-money": float_money,
    "unvalidated-file-write": unvalidated_file_write,
    "manual-csv": manual_csv,
    "missing-tests": missing_tests,
}


def _statement(lines: list[DiffLine], start: int, limit: int = 12) -> str:
    """The line at `start` plus its continuation lines, until the brackets it opens are closed."""
    depth, collected = 0, []
    for line in lines[start : start + limit]:
        code = line.text.split("#")[0]
        collected.append(code)
        depth += sum(code.count(c) for c in "([{") - sum(code.count(c) for c in ")]}")
        if depth <= 0:
            break
    return "\n".join(collected)


def run_pattern_rules(diff: ParsedDiff, policy: Policy) -> list[Finding]:
    """Exact checks that are data, not code: one file each under knowledge/rules."""
    found = []
    for rule in policy.knowledge.rules:
        if rule.id in policy.disabled_rules:
            continue
        for file in diff.files:
            if not rule.applies(file.path) or (policy.is_test(file.path) and not rule.include_tests):
                continue
            visible = [ln for ln in file.lines if ln.kind != "-"]
            for index, line in enumerate(visible):
                if line.kind != "+" or not rule.pattern.search(line.text.split("#")[0]):
                    continue
                if rule.unless and rule.unless.search(_statement(visible, index)):
                    continue
                found.append(
                    _finding(
                        rule.id,
                        file,
                        line,
                        severity=rule.severity,
                        category=rule.category,
                        title=rule.title,
                        rationale=rule.rationale,
                        suggestion=rule.suggestion,
                    )
                )
    return found


def run_rules(diff: ParsedDiff, policy: Policy) -> list[Finding]:
    findings: list[Finding] = []
    for rule_id, rule in RULES.items():
        if rule_id not in policy.disabled_rules:
            findings.extend(rule(diff, policy))
    return findings + run_pattern_rules(diff, policy)
