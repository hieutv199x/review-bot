"""Claude through the Claude Code CLI in headless mode (`claude -p`).

Useful when the machine is already signed in to Claude Code and has no API key:
the CLI brings its own credentials. It is used here as a plain text-in, text-out
model. Every agent feature is switched off (no tools, no MCP servers, no skills,
no user or project settings), and the process runs in an empty temporary
directory, so the model cannot read files or run commands; it only sees the
prompt it is given.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from typing import Callable

from .base import ModelError

Runner = Callable[[list[str], str, float, str], tuple[int, str, str]]


def _run(argv: list[str], stdin: str, timeout: float, cwd: str) -> tuple[int, str, str]:
    done = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    return done.returncode, done.stdout, done.stderr


class ClaudeCliClient:
    def __init__(
        self,
        model: str | None = None,
        *,
        timeout: float = 600.0,
        executable: str | None = None,
        runner: Runner | None = None,
    ):
        self._exe = executable or shutil.which("claude")
        if not self._exe:
            raise ModelError("the 'claude' command was not found; install Claude Code and sign in")
        self.model = model  # None: whatever model the CLI is configured to use
        self.name = f"{model or 'default model'} via Claude Code CLI"
        self.timeout = timeout
        self._runner = runner or _run
        self.cost_usd = 0.0

    def _argv(self, system: str) -> list[str]:
        argv = [
            self._exe, "-p",
            "--output-format", "json",
            "--system-prompt", system,
            "--tools", "",  # no built-in tools: the model can only answer
            "--strict-mcp-config",  # no MCP servers
            "--disable-slash-commands",  # no skills
            "--setting-sources", "",  # no user/project settings, hooks or CLAUDE.md
            "--no-session-persistence",
        ]  # fmt: skip
        if self.model:
            argv += ["--model", self.model]
        return argv

    def complete(self, *, task: str, system: str, user: str, meta: dict) -> str:
        try:
            with tempfile.TemporaryDirectory(prefix="reviewbot-") as empty_dir:
                code, out, err = self._runner(self._argv(system), user, self.timeout, empty_dir)
        except subprocess.TimeoutExpired as exc:
            raise ModelError(f"the claude CLI did not answer within {self.timeout:.0f}s") from exc
        except OSError as exc:
            raise ModelError(f"could not start the claude CLI: {exc}") from exc

        try:
            payload = json.loads(out)
        except ValueError:
            payload = None
        if not isinstance(payload, dict):
            detail = (err or out).strip().splitlines()[-1][:200] if (err or out).strip() else "no output"
            raise ModelError(f"the claude CLI failed (exit {code}): {detail}")

        if isinstance(payload.get("modelUsage"), dict) and payload["modelUsage"]:
            self.name = f"{', '.join(payload['modelUsage'])} via Claude Code CLI"
        self.cost_usd += float(payload.get("total_cost_usd") or 0)

        if payload.get("is_error") or payload.get("subtype") != "success":
            reason = str(payload.get("result") or payload.get("subtype") or "unknown error")[:200]
            raise ModelError(f"the claude CLI reported an error: {reason}")
        if payload.get("stop_reason") == "max_tokens":
            raise ModelError("the response was cut off at the CLI's output limit")
        result = payload.get("result")
        if not isinstance(result, str) or not result.strip():
            raise ModelError("the claude CLI returned an empty answer")
        return result
