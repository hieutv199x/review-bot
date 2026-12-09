"""The gateway: one place that knows which providers exist and how to build them.

Agents and CLIs ask for a provider by name. Adding a vendor means one client
class and one entry here; nothing else in the codebase changes.

Selection, most specific first: explicit argument, then the REVIEWBOT_PROVIDER
and REVIEWBOT_MODEL environment variables (a .env file counts), then defaults.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .base import ModelClient, ModelError


@dataclass(frozen=True)
class Provider:
    name: str
    summary: str
    default_model: str | None
    credentials: str  # how to authenticate, for help text
    sends_code_out: bool


PROVIDERS: dict[str, Provider] = {
    "mock": Provider("mock", "replays recorded responses, offline", None, "none", False),
    "anthropic": Provider(
        "anthropic", "Claude through the Anthropic SDK", "claude-opus-5-5", "ANTHROPIC_API_KEY or `ant auth login`", True
    ),
    "vercel": Provider(
        "vercel", "any model through Vercel AI Gateway", "deepseek/deepseek-v4-pro", "AI_GATEWAY_API_KEY", True
    ),
    "claude-cli": Provider(
        "claude-cli", "Claude through the Claude Code CLI, headless", None, "an existing Claude Code sign-in", True
    ),
    "none": Provider("none", "no model: deterministic rules only", None, "none", False),
}


def default_provider() -> str:
    return os.environ.get("REVIEWBOT_PROVIDER", "").strip() or "mock"


def resolve_model(provider: str, model: str | None = None) -> str | None:
    # REVIEWBOT_MODEL belongs to REVIEWBOT_PROVIDER; it must not leak into another provider.
    from_env = os.environ.get("REVIEWBOT_MODEL", "").strip() if provider == default_provider() else ""
    return model or from_env or PROVIDERS[provider].default_model


def create_client(
    provider: str | None = None, model: str | None = None, *, recordings_dir: str | Path | None = None
) -> ModelClient | None:
    """Build the client for a provider. Returns None for "none" (rules only)."""
    provider = provider or default_provider()
    if provider not in PROVIDERS:
        raise ModelError(f"unknown provider {provider!r}; choose one of: {', '.join(PROVIDERS)}")
    if provider == "none":
        return None
    if provider == "mock":
        from .mock import MockClient

        if recordings_dir is None:
            raise ModelError("the mock provider needs a recordings directory")
        return MockClient(recordings_dir)
    if provider == "anthropic":
        from .anthropic_sdk import AnthropicClient

        return AnthropicClient(resolve_model(provider, model))
    if provider == "claude-cli":
        from .claude_cli import ClaudeCliClient

        return ClaudeCliClient(resolve_model(provider, model))
    from .vercel import VercelGatewayClient

    return VercelGatewayClient(resolve_model(provider, model))


def load_env_file(path: str | Path) -> list[str]:
    """Load KEY=VALUE lines into the environment without overriding what is already set."""
    file = Path(path)
    if not file.is_file():
        return []
    loaded = []
    for raw in file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.removeprefix("export ").partition("=")
        key, value = key.strip(), value.strip().strip("\"'")
        if key and value and key not in os.environ:
            os.environ[key] = value
            loaded.append(key)
    return loaded
