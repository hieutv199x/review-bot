"""The one interface agents use to reach a model, whatever serves it."""

from __future__ import annotations

from typing import Protocol


class ModelError(RuntimeError):
    """The model could not produce a usable response."""


class ModelClient(Protocol):
    name: str

    def complete(self, *, task: str, system: str, user: str, meta: dict) -> str:
        """Return the model's raw text. `meta` is structured context for tracing and replay.

        Raw text on purpose: validating it is the guard's job, which keeps
        malformed output testable.
        """
        ...
