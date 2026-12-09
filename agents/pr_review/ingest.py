"""Input hygiene that runs before anything else sees the diff.

Secrets are replaced before parsing, so they never reach the model, the
trace log or the rendered review. The redaction marker itself is what the
hardcoded-secret rule looks for.
"""

from __future__ import annotations

import hashlib
import re

from .diff_parser import DiffError

MARKER = "[REDACTED:{kind}]"

_TOKEN_PATTERNS = [
    ("api-key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]
_ASSIGNMENT = re.compile(
    r"(?i)\b((?:\w*_)?(?:password|passwd|secret|token|api_?key))(\s*[=:]\s*)([\"'])([^\"'\s]{8,})\3"
)


def redact_secrets(text: str) -> tuple[str, int]:
    count = 0

    def assignment(match: re.Match) -> str:
        nonlocal count
        if match.group(4).startswith("[REDACTED:"):
            return match.group(0)
        count += 1
        quote = match.group(3)
        return f"{match.group(1)}{match.group(2)}{quote}{MARKER.format(kind='credential')}{quote}"

    for kind, pattern in _TOKEN_PATTERNS:
        text, hits = pattern.subn(MARKER.format(kind=kind), text)
        count += hits
    text = _ASSIGNMENT.sub(assignment, text)
    return text, count


def check_size(text: str, max_bytes: int) -> None:
    size = len(text.encode("utf-8", errors="replace"))
    if size > max_bytes:
        raise DiffError(
            f"diff is {size} bytes, over the {max_bytes} byte limit. "
            "Split the PR or raise limits.max_diff_bytes; it is not truncated silently."
        )
    if not text.strip():
        raise DiffError("diff is empty")


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()[:12]
