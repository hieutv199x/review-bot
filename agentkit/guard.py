"""Deterministic checks on model output.

Model text is untrusted input. Nothing it says reaches a human until it has
parsed, matched the contract, and been tied to something real by the agent's
own anchor check.
"""

from __future__ import annotations

import json
import re
from typing import Callable

from .contracts import ContractError, Dropped, Finding, finding_from_untrusted

FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


class GuardError(ValueError):
    """The response as a whole is unusable (as opposed to one finding being bad)."""


def parse_json_object(raw: str) -> dict:
    candidates = [raw.strip()]
    fenced = FENCE.search(raw)
    if fenced:
        candidates.append(fenced.group(1).strip())
    start, end = raw.find("{"), raw.rfind("}")
    if 0 <= start < end:
        candidates.append(raw[start : end + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise GuardError("response is not a JSON object")


def check_findings(
    payload: dict,
    *,
    source: str,
    anchor: Callable[[Finding], str | None],
    duplicate_of: Callable[[Finding], Finding | None],
    max_findings: int,
) -> tuple[list[Finding], list[Dropped]]:
    """Split a model payload into findings that hold up and ones that do not.

    `anchor` returns None when the finding points at something real (it may
    correct the finding in place), or the reason it does not. `duplicate_of`
    returns the existing finding that already says the same thing, if any.
    """
    items = payload.get("findings")
    if not isinstance(items, list):
        raise GuardError("response has no 'findings' list")

    kept: list[Finding] = []
    dropped: list[Dropped] = []
    for item in items:
        raw_item = item if isinstance(item, dict) else {"value": repr(item)[:200]}
        try:
            finding = finding_from_untrusted(item, source=source)
        except ContractError as exc:
            dropped.append(Dropped(reason=str(exc), stage="contract", payload=raw_item))
            continue
        problem = anchor(finding)
        if problem:
            dropped.append(Dropped(reason=problem, stage="anchor", payload=raw_item))
            continue
        duplicate = duplicate_of(finding)
        if duplicate:
            dropped.append(
                Dropped(reason=f"already reported by {duplicate.source}", stage="duplicate", payload=raw_item)
            )
            continue
        kept.append(finding)

    kept.sort(key=lambda f: f.severity_rank)
    for extra in kept[max_findings:]:
        dropped.append(Dropped(reason=f"over the limit of {max_findings} findings", stage="cap", payload=extra.to_dict()))
    return kept[:max_findings], dropped
