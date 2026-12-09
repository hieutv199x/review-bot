[Back to the README](../README.md)

# Choosing a model

Every model call goes through one gateway (`agentkit/gateway/`). A provider is
picked by name; the pipeline never knows which one it got.

| `--provider` | What runs | Needs |
|---|---|---|
| `mock` (default) | Recorded responses, offline | nothing |
| `vercel` | Any model behind Vercel AI Gateway, default `deepseek/deepseek-v4-pro` | `AI_GATEWAY_API_KEY` |
| `claude-cli` | Claude through the Claude Code CLI in headless mode (`claude -p`), with tools, MCP, skills and settings switched off | An existing Claude Code sign-in |
| `anthropic` | Claude through the Anthropic SDK, default `claude-opus-5-5` | `pip install 'anthropic>=1.0'` and `ANTHROPIC_API_KEY` |
| `none` | No model, rules only | nothing |

```bash
cp .env.example .env        # then put your key in .env (gitignored)
python review_bot.py sample_diff.txt                                   # uses REVIEWBOT_PROVIDER / REVIEWBOT_MODEL from .env
python review_bot.py sample_diff.txt --provider vercel --model deepseek/deepseek-v4.1-flash
python -m evals.run_eval    # scores whichever provider .env selects
```

`vercel`, `anthropic` and `claude-cli` send the diff off the machine, which is why none of them is
the default. Unit tests always run offline, whatever `.env` says. Adding a vendor
is one client class plus one entry in `agentkit/gateway/registry.py`.
