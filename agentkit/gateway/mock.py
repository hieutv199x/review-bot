"""Offline clients: recorded responses for demos, scripted responses for tests."""

from __future__ import annotations

import json
from pathlib import Path

from .base import ModelError


class MockClient:
    """Replays hand-written recordings keyed by input fingerprint. No network.

    This demonstrates the plumbing around the model, not model quality. For an
    input with no recording it proposes nothing, and the review says so.
    """

    def __init__(self, recordings_dir: str | Path):
        self.recordings_dir = Path(recordings_dir)
        self.name = "mock (recorded responses)"

    def _recording(self, key: str) -> dict | None:
        path = self.recordings_dir / f"{key}.json"
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def has_recording(self, key: str) -> bool:
        return self._recording(key) is not None

    def complete(self, *, task: str, system: str, user: str, meta: dict) -> str:
        recording = self._recording(str(meta.get("input_id", "")))
        if task == "find":
            return json.dumps({"findings": recording["find"]}) if recording else '{"findings": []}'
        if task == "verify":
            verdicts = recording.get("verify", {}) if recording else {}
            verdict = verdicts.get(str(meta.get("title", "")))
            return json.dumps(verdict or {"verdict": "uncertain", "reason": "no recorded verdict"})
        raise ModelError(f"mock has no behaviour for task {task!r}")


class ScriptedClient:
    """Returns queued responses in order; an Exception in the queue is raised. For tests."""

    def __init__(self, responses: list):
        self.responses = list(responses)
        self.calls: list[dict] = []
        self.name = "scripted"

    def complete(self, *, task: str, system: str, user: str, meta: dict) -> str:
        self.calls.append({"task": task, "system": system, "user": user, "meta": meta})
        if not self.responses:
            raise ModelError("scripted client ran out of responses")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
