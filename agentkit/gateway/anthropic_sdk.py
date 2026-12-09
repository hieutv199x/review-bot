"""Claude through the official Anthropic SDK."""

from __future__ import annotations

from .base import ModelError

DEFAULT_MODEL = "claude-opus-5-5"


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
        self.model = model or DEFAULT_MODEL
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
