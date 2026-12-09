import json

import pytest

from agentkit.gateway import PROVIDERS, ModelError, create_client, load_env_file, resolve_model
from agentkit.gateway.mock import MockClient
from agentkit.gateway.vercel import VercelGatewayClient

from .helpers import ROOT


def reply(content="{\"findings\": []}", finish="stop", status=200):
    body = {"choices": [{"message": {"content": content}, "finish_reason": finish}], "usage": {"prompt_tokens": 7, "completion_tokens": 3}}
    return status, json.dumps(body)


class FakeTransport:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, url, headers, body, timeout):
        self.requests.append({"url": url, "headers": headers, "body": json.loads(body)})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def vercel(monkeypatch, *responses, **kwargs):
    monkeypatch.setenv("AI_GATEWAY_API_KEY", "test-key")
    monkeypatch.delenv("AI_GATEWAY_BASE_URL", raising=False)
    transport = FakeTransport(*responses)
    kwargs.setdefault("output_limit", lambda base_url, model: None)  # no network in tests
    client = VercelGatewayClient(kwargs.pop("model", None), transport=transport, sleep=lambda _: None, **kwargs)
    return client, transport


def ask(client):
    return client.complete(task="find", system="SYS", user="USER", meta={})


def test_vercel_request_shape_and_default_model(monkeypatch):
    client, transport = vercel(monkeypatch, reply("hello"))
    assert ask(client) == "hello"
    sent = transport.requests[0]
    assert sent["url"] == "https://ai-gateway.vercel.sh/v1/chat/completions"
    assert sent["headers"]["Authorization"] == "Bearer test-key"
    assert sent["body"]["model"] == "deepseek/deepseek-v4-pro"
    assert sent["body"]["messages"] == [{"role": "system", "content": "SYS"}, {"role": "user", "content": "USER"}]
    assert client.usage == {"calls": 1, "prompt_tokens": 7, "completion_tokens": 3}
    assert "deepseek/deepseek-v4-pro" in client.name


def test_vercel_retries_transient_failures(monkeypatch):
    client, transport = vercel(monkeypatch, (503, "busy"), TimeoutError("slow"), reply("ok"))
    assert ask(client) == "ok" and len(transport.requests) == 3


def test_vercel_gives_up_after_the_retry_budget(monkeypatch):
    client, transport = vercel(monkeypatch, (500, "a"), (500, "b"), max_retries=1)
    with pytest.raises(ModelError, match="gateway error 500"):
        ask(client)
    assert len(transport.requests) == 2


@pytest.mark.parametrize(
    "response, message",
    [
        ((401, "nope"), "rejected the credentials"),
        ((404, "nope"), "does not know the model"),
        ((400, "bad"), "gateway error 400"),
        ((200, "<html>"), "unexpected shape"),
        ((200, json.dumps({"choices": []})), "unexpected shape"),
        (reply("   "), "no text"),
        (reply("partial", finish="length"), "cut off"),
    ],
)
def test_vercel_failures_become_model_errors_without_retrying(monkeypatch, response, message):
    client, transport = vercel(monkeypatch, response)
    with pytest.raises(ModelError, match=message):
        ask(client)
    assert len(transport.requests) == 1


def test_vercel_error_never_contains_the_key(monkeypatch):
    client, _ = vercel(monkeypatch, (400, "bad request"))
    with pytest.raises(ModelError) as caught:
        ask(client)
    assert "test-key" not in str(caught.value)


def test_vercel_needs_a_key(monkeypatch):
    monkeypatch.delenv("AI_GATEWAY_API_KEY", raising=False)
    monkeypatch.delenv("VERCEL_OIDC_TOKEN", raising=False)
    with pytest.raises(ModelError, match="AI_GATEWAY_API_KEY is not set"):
        VercelGatewayClient()


def test_registry_builds_each_provider(monkeypatch):
    monkeypatch.setenv("AI_GATEWAY_API_KEY", "test-key")
    assert create_client("none") is None
    assert isinstance(create_client("mock", recordings_dir=ROOT / "evals/recordings"), MockClient)
    assert create_client("vercel", "deepseek/deepseek-v4.1-flash").model == "deepseek/deepseek-v4.1-flash"
    with pytest.raises(ModelError, match="unknown provider"):
        create_client("carrier-pigeon")


def test_model_selection_order(monkeypatch):
    monkeypatch.setenv("REVIEWBOT_PROVIDER", "vercel")
    monkeypatch.setenv("REVIEWBOT_MODEL", "deepseek/deepseek-v3.2")
    assert resolve_model("vercel", "deepseek/deepseek-r1") == "deepseek/deepseek-r1"  # explicit wins
    assert resolve_model("vercel") == "deepseek/deepseek-v3.2"  # then the environment
    assert resolve_model("anthropic") == "claude-opus-5-5"  # env model does not leak to another provider
    monkeypatch.delenv("REVIEWBOT_MODEL")
    assert resolve_model("vercel") == "deepseek/deepseek-v4-pro"  # then the provider default


def test_pipeline_runs_through_the_vercel_client(monkeypatch):
    from agentkit.trace import Tracer
    from agents.pr_review.pipeline import run_review

    from .helpers import POLICY, SAMPLE

    finding = {
        "file": "billing/invoice.py",
        "line": 40,
        "severity": "high",
        "category": "data-integrity",
        "title": "Export ignores total_override",
        "rationale": "The export writes total() and never reads total_override.",
        "evidence": "f.write(",
    }
    client, transport = vercel(
        monkeypatch,
        reply("```json\n" + json.dumps({"findings": [finding]}) + "\n```"),
        reply(json.dumps({"verdict": "upheld", "reason": "The write call formats self.total()."})),
    )
    result = run_review(SAMPLE, policy=POLICY, client=client, tracer=Tracer(None))
    llm = [f for f in result.findings if f.source == "llm"]
    assert [f.status for f in llm] == ["verified"] and result.degraded == ""
    assert "via Vercel AI Gateway" in result.model
    assert "<untrusted_diff>" in transport.requests[0]["body"]["messages"][1]["content"]


def test_env_file_fills_gaps_but_never_overrides(tmp_path, monkeypatch):
    monkeypatch.setenv("REVIEWBOT_PROVIDER", "mock")
    monkeypatch.delenv("AI_GATEWAY_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text('# comment\nREVIEWBOT_PROVIDER=vercel\nexport AI_GATEWAY_API_KEY="abc"\nEMPTY=\nnot a pair\n')
    assert load_env_file(env) == ["AI_GATEWAY_API_KEY"]
    import os

    assert os.environ["REVIEWBOT_PROVIDER"] == "mock" and os.environ["AI_GATEWAY_API_KEY"] == "abc"
    monkeypatch.delenv("AI_GATEWAY_API_KEY")
    assert load_env_file(tmp_path / "missing.env") == []


def test_vercel_uses_the_models_published_output_limit_up_to_a_ceiling(monkeypatch):
    monkeypatch.delenv("REVIEWBOT_MAX_TOKENS", raising=False)
    small, t1 = vercel(monkeypatch, reply("ok"), output_limit=lambda base_url, model: 16000)
    huge, t2 = vercel(monkeypatch, reply("ok"), output_limit=lambda base_url, model: 1_000_000)
    ask(small), ask(huge)
    assert t1.requests[0]["body"]["max_tokens"] == 16000
    assert t2.requests[0]["body"]["max_tokens"] == 128000


def test_vercel_falls_back_to_fixed_budgets_when_the_limit_is_unknown(monkeypatch):
    monkeypatch.delenv("REVIEWBOT_MAX_TOKENS", raising=False)
    client, transport = vercel(monkeypatch, (400, "max_tokens is too large for this model"), reply("ok"), reply("again"))
    assert ask(client) == "ok" and ask(client) == "again"
    assert [r["body"]["max_tokens"] for r in transport.requests] == [32000, 8000, 8000]


def test_vercel_output_budget_can_be_set(monkeypatch):
    monkeypatch.setenv("REVIEWBOT_MAX_TOKENS", "12345")
    client, transport = vercel(monkeypatch, reply("ok"))
    ask(client)
    assert transport.requests[0]["body"]["max_tokens"] == 12345


# --- Claude Code CLI, headless ---------------------------------------------------


def cli_client(*answers, model=None):
    from agentkit.gateway.claude_cli import ClaudeCliClient

    calls, queue = [], list(answers)

    def runner(argv, stdin, timeout, cwd):
        calls.append({"argv": argv, "stdin": stdin, "cwd": cwd})
        return queue.pop(0)

    return ClaudeCliClient(model, executable="/fake/claude", runner=runner), calls


def cli_ok(text, **extra):
    payload = {"subtype": "success", "is_error": False, "result": text, "stop_reason": "end_turn"} | extra
    return (0, json.dumps(payload), "")


def test_claude_cli_sends_the_prompt_on_stdin_with_every_agent_feature_off():
    client, calls = cli_client(cli_ok("answer", modelUsage={"claude-x": {}}, total_cost_usd=0.02), model="sonnet")
    assert ask(client) == "answer"
    argv = calls[0]["argv"]
    assert argv[:2] == ["/fake/claude", "-p"]
    assert argv[argv.index("--tools") + 1] == ""
    assert argv[argv.index("--setting-sources") + 1] == ""
    assert {"--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"} <= set(argv)
    assert argv[argv.index("--model") + 1] == "sonnet"
    assert calls[0]["stdin"] not in argv  # the diff travels on stdin, not on the command line
    assert "claude-x" in client.name and client.cost_usd == 0.02


def test_claude_cli_failures_become_model_errors():
    for answer in [
        (1, "", "Not logged in"),
        (0, "not json", ""),
        cli_ok("", ),
        (0, json.dumps({"subtype": "error_during_execution", "is_error": True, "result": "boom"}), ""),
        cli_ok("partial", stop_reason="max_tokens"),
    ]:
        client, _ = cli_client(answer)
        with pytest.raises(ModelError):
            ask(client)


def test_claude_cli_is_a_registered_provider():
    assert "claude-cli" in PROVIDERS and PROVIDERS["claude-cli"].sends_code_out
