"""A tolerant unified-diff parser.

Hunk headers are treated as a hint, not a contract: the start line is used,
the declared line counts are only compared against what is actually there.
Real-world diffs get hand-edited, truncated and pasted, and a review tool
that refuses them is a review tool people route around.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
GIT_HEADER_RE = re.compile(r"^diff --git a/(.+?) b/(.+)$")


class DiffError(ValueError):
    """The input is not usable as a diff."""


@dataclass
class DiffLine:
    kind: str  # "+", "-" or " "
    text: str
    old_no: int | None
    new_no: int | None


@dataclass
class FileDiff:
    path: str
    lines: list[DiffLine] = field(default_factory=list)

    def added(self) -> list[DiffLine]:
        return [ln for ln in self.lines if ln.kind == "+"]

    def new_line(self, number: int) -> DiffLine | None:
        """The added or context line at this new-file line number, if visible in the diff."""
        for ln in self.lines:
            if ln.new_no == number and ln.kind != "-":
                return ln
        return None


@dataclass
class ParsedDiff:
    files: list[FileDiff]
    warnings: list[str] = field(default_factory=list)

    def file(self, path: str) -> FileDiff | None:
        for f in self.files:
            if f.path == path:
                return f
        return None

    def render_numbered(self, path: str | None = None) -> str:
        """Diff text with new-file line numbers, the form the model is shown."""
        out: list[str] = []
        for f in self.files:
            if path is not None and f.path != path:
                continue
            out.append(f"=== {f.path}")
            for ln in f.lines:
                number = f"{ln.new_no:>5}" if ln.new_no is not None and ln.kind != "-" else "     "
                out.append(f"{number} {ln.kind} {ln.text}")
        return "\n".join(out)


def _strip_prefix(path: str) -> str:
    path = path.strip().split("\t")[0]
    if path.startswith(("a/", "b/")):
        return path[2:]
    return path


def parse_diff(text: str) -> ParsedDiff:
    files: list[FileDiff] = []
    warnings: list[str] = []
    current: FileDiff | None = None
    in_hunk = False
    old_no = new_no = 0
    hunk_meta: tuple[str, int, int, int, int] | None = None  # header, declared old/new, seen old/new

    def close_hunk() -> None:
        nonlocal hunk_meta, in_hunk
        if hunk_meta is not None and current is not None:
            header, want_old, want_new, seen_old, seen_new = hunk_meta
            # A trailing blank separator line is counted as context; tolerate it.
            if (want_old, want_new) not in {(seen_old, seen_new), (seen_old - 1, seen_new - 1)}:
                warnings.append(
                    f"{current.path}: hunk header '{header}' declares {want_old} old / "
                    f"{want_new} new lines but {seen_old} / {seen_new} were found; "
                    "line numbers are best-effort"
                )
        hunk_meta = None
        in_hunk = False

    lines = text.splitlines()
    for index, raw in enumerate(lines):
        git_header = GIT_HEADER_RE.match(raw)
        if git_header:
            close_hunk()
            current = FileDiff(path=git_header.group(2).strip())
            files.append(current)
            continue

        is_file_header = raw.startswith("--- ") and index + 1 < len(lines) and lines[index + 1].startswith("+++ ")
        if is_file_header:
            close_hunk()
            continue
        if raw.startswith("+++ ") and not in_hunk:
            path = _strip_prefix(raw[4:])
            if path != "/dev/null":
                if current is None or (current.lines and current.path != path):
                    current = FileDiff(path=path)
                    files.append(current)
                else:
                    current.path = path
            continue

        hunk = HUNK_RE.match(raw)
        if hunk:
            close_hunk()
            if current is None:
                current = FileDiff(path="(unknown file)")
                files.append(current)
                warnings.append("hunk found before any file header; file name is unknown")
            old_no = int(hunk.group(1))
            new_no = int(hunk.group(3))
            want_old = int(hunk.group(2)) if hunk.group(2) is not None else 1
            want_new = int(hunk.group(4)) if hunk.group(4) is not None else 1
            hunk_meta = (hunk.group(0), want_old, want_new, 0, 0)
            in_hunk = True
            continue

        if not in_hunk or current is None:
            continue  # index lines, mode lines, commit messages, noise
        if raw.startswith("\\"):
            continue  # "\ No newline at end of file"

        header, want_old, want_new, seen_old, seen_new = hunk_meta  # type: ignore[misc]
        if raw.startswith("+"):
            current.lines.append(DiffLine("+", raw[1:], None, new_no))
            new_no += 1
            seen_new += 1
        elif raw.startswith("-"):
            current.lines.append(DiffLine("-", raw[1:], old_no, None))
            old_no += 1
            seen_old += 1
        else:
            # Context. A fully empty line is context whose leading space was stripped.
            current.lines.append(DiffLine(" ", raw[1:] if raw.startswith(" ") else raw, old_no, new_no))
            old_no += 1
            new_no += 1
            seen_old += 1
            seen_new += 1
        hunk_meta = (header, want_old, want_new, seen_old, seen_new)

    close_hunk()
    files = [f for f in files if f.lines]
    if not files:
        raise DiffError("no changed lines found: input does not look like a unified diff")
    return ParsedDiff(files=files, warnings=warnings)
