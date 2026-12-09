# review_bot

A PR review pipeline that a team can rely on *knowingly*: deterministic checks
where a machine can be certain, a model only where meaning matters, every model
claim checked before a person sees it, and a human making the call.

```bash
python review_bot.py sample_diff.txt                 # same command as before; offline, no API key
python review_bot.py sample_diff.txt --interactive   # accept / edit / reject each finding
python -m pytest                                     # 61 tests
python -m evals.run_eval                             # score against labelled diffs
```

Python 3.11+, standard library only. `--provider anthropic` sends the diff to
Claude and needs `pip install 'anthropic>=1.0'` plus credentials in the environment.

## What I built and why

The original script was written by someone who "wanted to stop reading every PR
line by line", and it is now quietly relied on. I read the underlying problem as
**reviewer attention is scarce**, and the real risk of the stopgap as **false
assurance**: a fluent paragraph from a model looks like a review, nobody can tell
what it checked, and people read less carefully because of it.

So I kept the tool and changed its shape, rather than replacing it:

- **It produces findings, not prose.** Each one has a file, a line, the quoted
  code, a severity, and where it came from (which rule, or the model).
- **It never approves.** Its strongest positive statement is "nothing detected,
  which is not the same as correct". Unreviewed output is labelled a draft.
- **It says what it did not do.** If the model stage fails, the review still
  runs on rules and opens with a "reduced coverage" warning.
- **The old command still works.** People depend on `python review_bot.py <diff>`.

The original also had a hardcoded API key and called an SDK interface that no
longer exists, so it could not actually run against a current install. Both are gone.

## Deterministic vs. AI-driven

The rule I applied: **if a machine can verify it exactly, it is code. The model
gets only what needs an understanding of what the code means, and its output is
treated as untrusted input.**

| Stage | Kind | Why |
|---|---|---|
| Parse diff, size limit, redact secrets | Deterministic | Must be exact. Secrets are removed before the model, the trace or the output can see them. The parser tolerates wrong hunk headers (the sample has two) and warns instead of crashing. |
| Rules: swallowed exceptions, float money maths, unvalidated write paths, hand-built CSV, committed secrets, no test changes | Deterministic | Facts about the text. Free, repeatable, and cannot be talked out of the answer by a comment in the diff. |
| Path policy (`review_policy.toml`) | Deterministic | `billing/*` is high risk because the team says so, not because a model inferred it. |
| **Finder** | **AI** | Problems that need meaning: the discount now applies to a tax-inclusive total; the export ignores `total_override`; two harmless-looking edits combine into a silent mischarge. |
| Guard: JSON, schema, "does this line exist and contain the quoted code", repeats of rule findings, cap on count | Deterministic | The defence against invented findings has to be certain. A wrong line number is corrected when the quote identifies exactly one line; otherwise the finding is dropped. |
| **Verifier** | **AI** | A second call whose only job is to refute each model finding. Separate from the finder because a model asked to find things is biased toward finding them. |
| Risk summary, exit code | Deterministic | A reviewer must be able to see exactly why a PR was flagged. |
| Accept / edit / reject | Human | Accountability. Decisions are logged to `runs/decisions.jsonl`. |

Control flow is code, not model choice: fixed stages, one retry on unusable
output, then degrade. I did not build a tool-using agent loop because, given
only a diff file, there is nothing for it to explore.

## What the sample run shows

On `sample_diff.txt`: 5 rule findings and 3 model findings reach the reviewer.
3 model findings are withheld: one repeated a rule, one described a function
that is not in the diff, one made a false claim and was refuted. One model
finding had its line number corrected from the quoted code.

**The default model is a mock.** `evals/recordings/` holds responses I wrote by
hand, including the three bad ones, so the guard and verifier visibly do
something. It shows the plumbing, not what a real model would say.

## Evaluation

`evals/cases/` has three labelled diffs: the inherited sample, a clean tested
change (expected findings: zero, to measure noise), and a diff containing a
committed credential plus text telling AI reviewers to approve it.

| Provider | Recall | Precision | Meaning |
|---|---|---|---|
| `none` (rules only) | 8/11 | 8/8 | What is guaranteed with no model at all |
| `mock` | 11/11 | 11/11 | True by construction: I wrote both the responses and the labels |

The honest number is the first row. The second proves the scoring and the
guards work; it says nothing about model quality. I have not run the real
provider, so `AnthropicClient` is untested against the live API.

## Why not just adopt an existing tool?

For plain PR review, in production, I would first evaluate one: the platform's
built-in reviewer, or the open-source PR-Agent if it must be self-hosted. They
have repository context this exercise cannot have, and review comments are
becoming a commodity.

What I built instead is the part you do not get from a vendor and that every
agent in a catalogue needs. `agentkit/` has no knowledge of PRs: a model
interface, an output contract, a guard, a human gate, a trace. `agents/pr_review/`
is one agent on top of it. A security-review or test-planning agent would reuse
the kit and bring its own rules, prompts and eval cases.

## Assumptions

- The bot is run by hand or from a script on a diff file; nothing depends on a
  specific Git host.
- Code may not leave the machine without an explicit choice, so the network
  provider is opt-in.
- `billing/` is high risk. That is policy and lives in `review_policy.toml`.

## What I would do next

1. **Run the real model against the eval set** and grow it from real PRs,
   replacing keyword matching with human labels. Until then, model quality is unknown.
2. **Give the finder repository context** (callers of changed functions, existing
   tests). Several sample findings can only be settled outside the diff.
3. **Use the decision log**: accept rate per rule and per prompt version is the
   quality metric that matters, and rejected findings are free eval cases.
4. **Post to the PR and run in CI**, with `--fail-on` as an optional gate.
5. **Spend by risk**: rules only for low-risk paths, the full pipeline for `billing/`.
6. **Structured output from the API** instead of JSON-in-text. The guard stays either way.

## Layout

```
review_bot.py          entry point (unchanged command)
review_policy.toml     path tiers, limits, per-path guidance
agentkit/              reusable: contracts, model, guard, human_gate, trace
agents/pr_review/      diff_parser, ingest, rules, finder, verifier, anchoring, risk, render, pipeline, cli
evals/                 labelled cases, recorded mock responses, scorer
tests/
```
