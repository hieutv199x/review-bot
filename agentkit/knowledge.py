"""Review knowledge kept as data: versioned files a team edits without touching code.

A knowledge directory holds two kinds of entry, one file each:

    skills/<id>.md    guidance shown to the model for the files it applies to
    rules/<id>.toml   an exact check expressed as a pattern, run without a model

Every entry carries an id, a version and a change note. `knowledge.lock` records
the version and content hash of each entry, so content cannot change without a
version bump, and a pull request that touches knowledge shows exactly what moved.
Each review records the fingerprint of the knowledge it ran with.

    python -m agentkit.knowledge check          # validate entries and the lock
    python -m agentkit.knowledge lock           # accept the current versions
    python -m agentkit.knowledge list
    python -m agentkit.knowledge which billing/invoice.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tomllib
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path

from .contracts import CATEGORIES, SEVERITIES

ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
CHANGE = re.compile(r"^v(\d+) \d{4}-\d{2}-\d{2}: \S")
MAX_SKILL_CHARS = 1500  # guidance is prompt text: keep each entry short enough to be read
LOCK_NAME = "knowledge.lock"


class KnowledgeError(ValueError):
    """The knowledge directory has an invalid entry."""


@dataclass(frozen=True)
class Skill:
    id: str
    version: int
    title: str
    applies_to: tuple[str, ...]
    body: str
    changes: tuple[str, ...]
    evals: tuple[str, ...]
    sha: str

    def applies(self, path: str) -> bool:
        return any(fnmatch(path, glob) for glob in self.applies_to)


@dataclass(frozen=True)
class PatternRule:
    id: str
    version: int
    title: str
    severity: str
    category: str
    rationale: str
    suggestion: str
    pattern: re.Pattern
    unless: re.Pattern | None  # the finding is dropped if this matches the same statement
    applies_to: tuple[str, ...]
    include_tests: bool
    topic: str  # words a model would use for the same problem, to drop its duplicates
    changes: tuple[str, ...]
    evals: tuple[str, ...]
    sha: str

    def applies(self, path: str) -> bool:
        return any(fnmatch(path, glob) for glob in self.applies_to)


@dataclass
class Knowledge:
    skills: list[Skill] = field(default_factory=list)
    rules: list[PatternRule] = field(default_factory=list)

    def entries(self) -> list[Skill | PatternRule]:
        return sorted([*self.skills, *self.rules], key=lambda e: e.id)

    def skills_for(self, paths: list[str]) -> list[tuple[Skill, list[str]]]:
        """The skills that apply to any of these paths, with the paths each one matched."""
        matched = [(skill, [p for p in paths if skill.applies(p)]) for skill in self.skills]
        return [(skill, hits) for skill, hits in matched if hits]

    def manifest(self) -> dict[str, dict]:
        return {e.id: {"version": e.version, "sha256": e.sha} for e in self.entries()}

    @property
    def fingerprint(self) -> str:
        """Changes whenever any entry changes. Recorded with every review."""
        if not self.skills and not self.rules:
            return "kb-none"
        digest = hashlib.sha256(json.dumps(self.manifest(), sort_keys=True).encode()).hexdigest()
        return f"kb-{digest[:10]}"


def _common(meta: dict, file: Path, problems: list[str]) -> dict | None:
    where = f"{file.parent.name}/{file.name}"
    ok = True

    def bad(message: str) -> None:
        nonlocal ok
        ok = False
        problems.append(f"{where}: {message}")

    entry_id = meta.get("id")
    if not isinstance(entry_id, str) or not ID.match(entry_id):
        bad("id must be lower-case words joined by hyphens")
    elif entry_id != file.stem:
        bad(f"id {entry_id!r} must match the file name")
    version = meta.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        bad("version must be a whole number, 1 or higher")
    if not isinstance(meta.get("title"), str) or not meta["title"].strip():
        bad("title is required")
    globs = meta.get("applies_to")
    if not isinstance(globs, list) or not globs or not all(isinstance(g, str) and g for g in globs):
        bad("applies_to must be a non-empty list of path globs")
    changes = meta.get("changes")
    if not isinstance(changes, list) or not changes or not all(isinstance(c, str) for c in changes):
        bad('changes must list what changed, newest first, e.g. "v2 2026-12-09: added rounding"')
    elif not all(CHANGE.match(c) for c in changes):
        bad('each change must look like "v2 2026-12-09: what changed"')
    elif isinstance(version, int) and not changes[0].startswith(f"v{version} "):
        bad(f"the first change entry must describe v{version}")
    evals = meta.get("evals", [])
    if not isinstance(evals, list) or not all(isinstance(e, str) for e in evals):
        bad("evals must be a list of eval case names")
    return meta if ok else None


def _sha(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()


def _load_skill(file: Path, problems: list[str]) -> Skill | None:
    text = file.read_text(encoding="utf-8")
    where = f"skills/{file.name}"
    parts = text.split("+++", 2)
    if len(parts) != 3 or parts[0].strip():
        problems.append(f"{where}: must start with a +++ header block, closed by +++")
        return None
    try:
        meta = tomllib.loads(parts[1])
    except tomllib.TOMLDecodeError as exc:
        problems.append(f"{where}: header is not valid TOML: {exc}")
        return None
    body = parts[2].strip()
    if not body:
        problems.append(f"{where}: the guidance text is empty")
    elif len(body) > MAX_SKILL_CHARS:
        problems.append(f"{where}: guidance is {len(body)} characters; the limit is {MAX_SKILL_CHARS}. Split it.")
    if _common(meta, file, problems) is None or not body or len(body) > MAX_SKILL_CHARS:
        return None
    return Skill(
        id=meta["id"],
        version=meta["version"],
        title=meta["title"].strip(),
        applies_to=tuple(meta["applies_to"]),
        body=body,
        changes=tuple(meta["changes"]),
        evals=tuple(meta.get("evals", [])),
        sha=_sha(file),
    )


def _load_rule(file: Path, problems: list[str]) -> PatternRule | None:
    where = f"rules/{file.name}"
    try:
        meta = tomllib.loads(file.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        problems.append(f"{where}: not valid TOML: {exc}")
        return None
    ok = _common(meta, file, problems) is not None
    if meta.get("severity") not in SEVERITIES:
        problems.append(f"{where}: severity must be one of {list(SEVERITIES)}")
        ok = False
    if meta.get("category") not in CATEGORIES:
        problems.append(f"{where}: category must be one of {list(CATEGORIES)}")
        ok = False
    for key in ("rationale", "pattern"):
        if not isinstance(meta.get(key), str) or not meta[key].strip():
            problems.append(f"{where}: {key} is required")
            ok = False
    compiled: dict[str, re.Pattern | None] = {"pattern": None, "unless": None, "topic": None}
    for key in compiled:
        value = meta.get(key)
        if isinstance(value, str) and value:
            try:
                compiled[key] = re.compile(value)
            except re.error as exc:
                problems.append(f"{where}: {key} is not a valid regular expression: {exc}")
                ok = False
    if not ok or compiled["pattern"] is None:
        return None
    return PatternRule(
        id=meta["id"],
        version=meta["version"],
        title=meta["title"].strip(),
        severity=meta["severity"],
        category=meta["category"],
        rationale=" ".join(meta["rationale"].split()),
        suggestion=" ".join(str(meta.get("suggestion", "")).split()),
        pattern=compiled["pattern"],
        unless=compiled["unless"],
        applies_to=tuple(meta["applies_to"]),
        include_tests=bool(meta.get("include_tests", False)),
        topic=str(meta.get("topic", "")),
        changes=tuple(meta["changes"]),
        evals=tuple(meta.get("evals", [])),
        sha=_sha(file),
    )


def load_knowledge(directory: str | Path) -> Knowledge:
    """Load every entry, or raise KnowledgeError listing everything that is wrong."""
    root = Path(directory)
    if not root.is_dir():
        raise KnowledgeError(f"knowledge directory not found: {root}")
    problems: list[str] = []
    knowledge = Knowledge()
    for file in sorted((root / "skills").glob("*.md")):
        skill = _load_skill(file, problems)
        if skill:
            knowledge.skills.append(skill)
    for file in sorted((root / "rules").glob("*.toml")):
        rule = _load_rule(file, problems)
        if rule:
            knowledge.rules.append(rule)
    ids = [e.id for e in knowledge.entries()]
    for duplicate in sorted({i for i in ids if ids.count(i) > 1}):
        problems.append(f"id {duplicate!r} is used by more than one entry")
    if problems:
        raise KnowledgeError("invalid knowledge:\n  " + "\n  ".join(problems))
    return knowledge


def read_lock(directory: str | Path) -> dict[str, dict]:
    file = Path(directory) / LOCK_NAME
    return json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}


def lock_problems(knowledge: Knowledge, locked: dict[str, dict]) -> tuple[list[str], list[str]]:
    """Returns (blocking, pending). Blocking: content changed without a version bump.
    Pending: legitimate changes that `lock` has not recorded yet."""
    blocking, pending = [], []
    current = knowledge.manifest()
    for entry_id, now in current.items():
        was = locked.get(entry_id)
        if was is None:
            pending.append(f"{entry_id}: new at v{now['version']}")
        elif now["sha256"] != was["sha256"]:
            if now["version"] <= was["version"]:
                blocking.append(
                    f"{entry_id}: content changed but the version is still v{now['version']}; "
                    f"raise it to v{was['version'] + 1} and add a change note"
                )
            else:
                pending.append(f"{entry_id}: v{was['version']} -> v{now['version']}")
        elif now["version"] != was["version"]:
            blocking.append(f"{entry_id}: version changed to v{now['version']} but the content did not")
    for entry_id in sorted(set(locked) - set(current)):
        pending.append(f"{entry_id}: removed")
    return blocking, pending


def write_lock(directory: str | Path, knowledge: Knowledge) -> None:
    text = json.dumps(knowledge.manifest(), indent=2, sort_keys=True) + "\n"
    (Path(directory) / LOCK_NAME).write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m agentkit.knowledge", description="Manage review knowledge.")
    parser.add_argument("command", choices=["check", "lock", "list", "which"])
    parser.add_argument("paths", nargs="*", help="for 'which': file paths to look up")
    parser.add_argument("--dir", default="knowledge")
    args = parser.parse_args(argv)
    try:
        knowledge = load_knowledge(args.dir)
    except KnowledgeError as exc:
        print(exc, file=sys.stderr)
        return 1
    blocking, pending = lock_problems(knowledge, read_lock(args.dir))

    if args.command == "list":
        print(f"knowledge {knowledge.fingerprint}")
        for entry in knowledge.entries():
            kind = "skill" if isinstance(entry, Skill) else "rule "
            print(f"  {kind} {entry.id:<28} v{entry.version:<3} {', '.join(entry.applies_to):<28} {entry.changes[0]}")
        return 0
    if args.command == "which":
        for path in args.paths:
            names = [f"{e.id}@v{e.version}" for e in knowledge.entries() if e.applies(path)]
            print(f"{path}: {', '.join(names) or 'nothing applies'}")
        return 0
    for line in blocking:
        print(f"ERROR   {line}", file=sys.stderr)
    if args.command == "lock":
        if blocking:
            return 1
        write_lock(args.dir, knowledge)
        for line in pending:
            print(f"locked  {line}")
        print(f"knowledge {knowledge.fingerprint}: {len(knowledge.skills)} skill(s), {len(knowledge.rules)} rule(s)")
        return 0
    for line in pending:
        print(f"PENDING {line} (run: python -m agentkit.knowledge lock)", file=sys.stderr)
    if blocking or pending:
        return 1
    print(f"ok: knowledge {knowledge.fingerprint}, {len(knowledge.skills)} skill(s), {len(knowledge.rules)} rule(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
