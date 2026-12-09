"""LLM gateway: every model call in the codebase goes through here."""

from .base import ModelClient, ModelError
from .mock import MockClient, ScriptedClient
from .registry import PROVIDERS, create_client, default_provider, load_env_file, resolve_model

__all__ = [
    "ModelClient",
    "ModelError",
    "MockClient",
    "ScriptedClient",
    "PROVIDERS",
    "create_client",
    "default_provider",
    "load_env_file",
    "resolve_model",
]
