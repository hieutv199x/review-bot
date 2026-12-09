"""Model access behind one small interface.

Agents never import a vendor SDK. They ask a ModelClient for text and hand
that text to the guard. The client returns raw text on purpose: validating
it is the guard's job, and that makes malformed output testable.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Protocol


class ModelError(RuntimeError):
    """The model could not produce a usable response."""


class ModelClient(Protocol):
    name: str

    def complete(self, *, task: str, system: str, user: str, meta: dict) -> str:
        """Return the model's raw text. `meta` is structured context for tracing and replay."""
        ...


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


class AnthropicClient:
    """Claude through the official SDK. Opt-in: nothing leaves the machine by default.

    Credentials come from the environment (`ant auth login` or ANTHROPIC_API_KEY).
    """

    def __init__(self, model: str | None = None, timeout: float = 120.0):
        try:
            import anthropic
        except ImportError as exc:
            raise ModelError("the 'anthropic' package is not installed: pip install anthropic") from exc
        self._anthropic = anthropic
        self.model = model or os.environ.get("REVIEWBOT_MODEL", "claude-opus-5-5")
        self.name = self.model
        self._client = anthropic.Anthropic(timeout=timeout, max_retries=2)

    def complete(self, *, task: str, system: str, user: str, meta: dict) -> str:
        anthropic = self._anthropic
        try:
            response = self._client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=system,
                output_config={"effort": "high"},
                # If a safety classifier declines, the API reruns on a fallback model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                messages=[{"role": "user", "content": user}],
            )
        except TypeError as exc:
            raise ModelError("the installed 'anthropic' SDK is too old: pip install -U 'anthropic>=1.0'") from exc
        except anthropic.AuthenticationError as exc:
            raise ModelError("authentication failed: run `ant auth login` or set ANTHROPIC_API_KEY") from exc
        except anthropic.RateLimitError as exc:
            raise ModelError("rate limited after retries") from exc
        except anthropic.APIStatusError as exc:
            raise ModelError(f"API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise ModelError("could not reach the API") from exc

        if response.stop_reason == "refusal":
            raise ModelError("the model declined this request")
        if response.stop_reason == "max_tokens":
            raise ModelError("the response was cut off at max_tokens")
        text = "".join(block.text for block in response.content if block.type == "text")
        if not text.strip():
            raise ModelError("the model returned no text")
        return text
