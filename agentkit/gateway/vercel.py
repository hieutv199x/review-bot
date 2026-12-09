"""Any model behind Vercel AI Gateway, through its OpenAI-compatible chat endpoint.

One key reaches many vendors, so the model is just a string such as
"deepseek/deepseek-v4-pro". Uses only the standard library: the request is
small enough that an SDK would add a dependency and nothing else.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Callable

from .base import ModelError

DEFAULT_MODEL = "deepseek/deepseek-v4-pro"
DEFAULT_BASE_URL = "https://ai-gateway.vercel.sh/v1"
RETRYABLE = {408, 429, 500, 502, 503, 504}
# Reasoning models spend output tokens on thinking before they answer, and on a
# large diff that can be tens of thousands. With no explicit budget the client
# asks the gateway what the model allows; these are the fallbacks if it cannot.
BUDGET_CEILING = 128000
DEFAULT_MAX_TOKENS = 32000
SMALL_MAX_TOKENS = 8000

Transport = Callable[[str, dict, bytes, float], tuple[int, str]]


def _http_post(url: str, headers: dict, body: bytes, timeout: float) -> tuple[int, str]:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


def _lookup_output_limit(base_url: str, model: str, timeout: float = 15.0) -> int | None:
    """The model's maximum output tokens as published by the gateway, or None if unknown."""
    try:
        with urllib.request.urlopen(f"{base_url}/models", timeout=timeout) as response:
            listing = json.loads(response.read().decode("utf-8", errors="replace"))
        for entry in listing.get("data", []):
            if entry.get("id") == model:
                limit = entry.get("max_tokens")
                return int(limit) if limit else None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, AttributeError):
        pass
    return None


class VercelGatewayClient:
    """Opt-in: sends the diff to Vercel, which forwards it to the model's provider."""

    def __init__(
        self,
        model: str | None = None,
        *,
        timeout: float = 180.0,
        max_retries: int = 2,
        max_tokens: int | None = None,
        transport: Transport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        output_limit: Callable[[str, str], int | None] = _lookup_output_limit,
    ):
        key = os.environ.get("AI_GATEWAY_API_KEY") or os.environ.get("VERCEL_OIDC_TOKEN")
        if not key:
            raise ModelError("AI_GATEWAY_API_KEY is not set (put it in your shell or in a .env file)")
        self._key = key
        self.base_url = os.environ.get("AI_GATEWAY_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
        self.model = model or DEFAULT_MODEL
        self.name = f"{self.model} via Vercel AI Gateway"
        self.timeout = timeout
        self.max_retries = max_retries
        configured = max_tokens or int(os.environ.get("REVIEWBOT_MAX_TOKENS", "0") or 0)
        self._configured = configured
        self._output_limit = output_limit
        self._budgets: list[int] = [configured] if configured else []
        self.max_tokens = configured
        self._transport = transport or _http_post
        self._sleep = sleep
        self.usage = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0}

    def _send(self, url: str, headers: dict, body: bytes) -> tuple[int, str]:
        status, text = 0, ""
        for attempt in range(self.max_retries + 1):
            try:
                status, text = self._transport(url, headers, body, self.timeout)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                status, text = 0, str(exc)
            if status == 200:
                break
            if (status in RETRYABLE or status == 0) and attempt < self.max_retries:
                self._sleep(2.0**attempt)
                continue
            break
        return status, text

    def complete(self, *, task: str, system: str, user: str, meta: dict) -> str:
        headers = {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}
        url = f"{self.base_url}/chat/completions"
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]

        if not self._budgets:
            # First call with no explicit budget: use what the model allows, capped.
            limit = self._output_limit(self.base_url, self.model)
            self._budgets = [min(limit, BUDGET_CEILING)] if limit else [DEFAULT_MAX_TOKENS, SMALL_MAX_TOKENS]
            self.max_tokens = self._budgets[0]

        status, text = 0, ""
        for budget in list(self._budgets):
            body = json.dumps({"model": self.model, "max_tokens": budget, "messages": messages}).encode("utf-8")
            status, text = self._send(url, headers, body)
            too_large = status == 400 and "max_tokens" in text.lower() and budget != self._budgets[-1]
            if not too_large:
                break
            self._budgets.remove(budget)  # this model caps output lower; remember for later calls
            self.max_tokens = self._budgets[0]

        if status == 0:
            raise ModelError(f"could not reach the gateway: {text[:200]}")
        if status in (401, 403):
            raise ModelError("the gateway rejected the credentials: check AI_GATEWAY_API_KEY")
        if status == 404:
            raise ModelError(f"the gateway does not know the model {self.model!r}")
        if status != 200:
            raise ModelError(f"gateway error {status}: {text[:200]}")

        try:
            payload = json.loads(text)
            choice = payload["choices"][0]
            content = choice["message"].get("content")
        except (json.JSONDecodeError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise ModelError("the gateway returned a response in an unexpected shape") from exc
        usage = payload.get("usage") or {}
        self.usage["calls"] += 1
        self.usage["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
        self.usage["completion_tokens"] += int(usage.get("completion_tokens") or 0)
        if choice.get("finish_reason") == "length":
            raise ModelError(
                f"the response was cut off at max_tokens={self.max_tokens}; raise REVIEWBOT_MAX_TOKENS"
            )
        if not isinstance(content, str) or not content.strip():
            raise ModelError("the model returned no text")
        return content
