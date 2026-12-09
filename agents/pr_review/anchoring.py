"""Ties a model finding to a real line of the diff, and spots repeats of rule findings."""

from __future__ import annotations

import re
from typing import Callable

from agentkit.contracts import Finding

from .diff_parser import ParsedDiff


def _norm(text: str) -> str:
    return " ".join(text.split())


def make_anchor(diff: ParsedDiff) -> Callable[[Finding], str | None]:
    def anchor(finding: Finding) -> str | None:
        file = diff.file(finding.file)
        if file is None:
            return f"file '{finding.file}' is not in the diff"
        quote = _norm(finding.evidence)
        line = file.new_line(finding.line)
        if line is not None and quote and quote in _norm(line.text):
            return None
        # Models are often off by a line or two. If the quote identifies exactly
        # one visible line, trust the quote and fix the number.
        matches = [ln for ln in file.lines if ln.kind != "-" and quote and quote in _norm(ln.text)]
        if len(matches) == 1 and matches[0].new_no is not None:
            finding.note = f"line corrected from {finding.line} to {matches[0].new_no} by matching the quoted code"
            finding.line = matches[0].new_no
            return None
        if line is None:
            return f"line {finding.line} of '{finding.file}' is not part of the diff"
        return "quoted evidence does not appear on the cited line"

    return anchor


# What each rule is about, in the words a model would use for the same thing.
# A model finding on the same line as a rule finding, on the same topic, is a repeat.
RULE_TOPICS = {
    "swallowed-exception": r"swallow|suppress|discard|silently (ignored|dropped)|hid(e|es|ing) (all |every )?(error|exception)",
    "float-money": r"float|decimal|rounding|precision",
    "unvalidated-file-write": r"path traversal|arbitrary (file|path)|overwrite|unvalidated|caller-supplied",
    "manual-csv": r"csv injection|escap|quot|csv\.writer|formula",
    "missing-tests": r"\btests?\b",
    "hardcoded-secret": r"secret|credential|api key|token|password",
}


def make_duplicate_check(
    rule_findings: list[Finding], extra_topics: dict[str, str] | None = None
) -> Callable[[Finding], Finding | None]:
    topics = RULE_TOPICS | (extra_topics or {})

    def duplicate_of(finding: Finding) -> Finding | None:
        text = f"{finding.title} {finding.rationale}".lower()
        for existing in rule_findings:
            topic = topics.get(existing.source.removeprefix("rule:"))
            same_place = (existing.file, existing.line) == (finding.file, finding.line)
            if same_place and topic and re.search(topic, text):
                return existing
        return None

    return duplicate_of
