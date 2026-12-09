"""Loads review_policy.toml: limits and which paths are high risk.

What the reviewer should look for is not here: that lives in the knowledge directory
the policy points at, and is loaded with it.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path

from agentkit.knowledge import Knowledge, KnowledgeError, load_knowledge

DEFAULT_TEST_GLOBS = ["tests/*", "*/tests/*", "test_*.py", "*/test_*.py", "*_test.py"]


class PolicyError(ValueError):
    """The policy file is missing or malformed."""


@dataclass
class PathRule:
    glob: str
    tier: str = "normal"
    tags: list[str] = field(default_factory=list)


@dataclass
class Policy:
    paths: list[PathRule] = field(default_factory=list)
    max_diff_bytes: int = 200_000
    max_llm_findings: int = 8
    disabled_rules: list[str] = field(default_factory=list)
    test_globs: list[str] = field(default_factory=lambda: list(DEFAULT_TEST_GLOBS))
    knowledge: Knowledge = field(default_factory=Knowledge)

    def matching(self, path: str) -> list[PathRule]:
        return [rule for rule in self.paths if fnmatch(path, rule.glob)]

    def tier(self, path: str) -> str:
        return "high" if any(r.tier == "high" for r in self.matching(path)) else "normal"

    def tags(self, path: str) -> set[str]:
        return {tag for rule in self.matching(path) for tag in rule.tags}

    def is_test(self, path: str) -> bool:
        return any(fnmatch(path, glob) for glob in self.test_globs)


def load_policy(path: str | Path | None) -> Policy:
    if path is None:
        return Policy()
    try:
        with open(path, "rb") as handle:
            data = tomllib.load(handle)
    except FileNotFoundError as exc:
        raise PolicyError(f"policy file not found: {path}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise PolicyError(f"policy file is not valid TOML: {exc}") from exc

    try:
        limits = data.get("limits", {})
        policy = Policy(
            max_diff_bytes=int(limits.get("max_diff_bytes", 200_000)),
            max_llm_findings=int(limits.get("max_llm_findings", 8)),
            disabled_rules=[str(r) for r in data.get("rules", {}).get("disabled", [])],
            test_globs=[str(g) for g in data.get("tests", {}).get("globs", DEFAULT_TEST_GLOBS)],
        )
        for entry in data.get("paths", []):
            if "instructions" in entry:
                raise PolicyError(
                    f"'instructions' for {entry.get('glob')!r} is no longer read from the policy file; "
                    "move it to a file in the knowledge directory's skills/ folder"
                )
            tier = str(entry.get("tier", "normal"))
            if tier not in ("high", "normal"):
                raise PolicyError(f"unknown tier {tier!r} for glob {entry.get('glob')!r}")
            policy.paths.append(
                PathRule(
                    glob=str(entry["glob"]),
                    tier=tier,
                    tags=[str(t) for t in entry.get("tags", [])],
                )
            )
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, PolicyError):
            raise
        raise PolicyError(f"policy file has an invalid entry: {exc}") from exc

    directory = data.get("knowledge", {}).get("dir")
    if directory:
        try:
            policy.knowledge = load_knowledge(Path(path).resolve().parent / str(directory))
        except KnowledgeError as exc:
            raise PolicyError(str(exc)) from exc
        from .rules import RULES  # imported late: rules imports this module

        clash = sorted({r.id for r in policy.knowledge.rules} & set(RULES))
        if clash:
            raise PolicyError(f"knowledge rule id(s) already used by a built-in rule: {', '.join(clash)}")
    return policy
