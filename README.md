# review_bot

A PR review pipeline a team can rely on *knowingly*: exact checks where a machine
can be certain, a model only where meaning matters, every model claim checked
before a person sees it, and a human making the call.

```bash
python review_bot.py sample_diff.txt                 # same command as before; offline, no API key
python review_bot.py sample_diff.txt --interactive   # accept / edit / reject each finding
python -m pytest                                     # 115 tests
python -m evals.run_eval                             # score against labelled diffs
```

Python 3.11+, standard library only. The default model is a mock that replays
recorded answers; real providers are opt-in ([docs/models.md](docs/models.md)).

## What I built and why

The original script exists because someone "wanted to stop reading every PR line
by line", and it is now quietly relied on. I read the underlying problem as
**reviewer attention is scarce**, and the risk of the stopgap as **false
assurance**: a fluent paragraph looks like a review, nobody can tell what it
checked, and people read less carefully because of it.

So I hardened it rather than replaced it:

- **Findings, not prose.** Each has a file, a line, the quoted code, a severity
  and its source (which rule, or the model).
- **It never approves.** The best it says is "nothing detected, which is not the
  same as correct". Output no human has reviewed is labelled a draft.
- **It says what it did not do.** If the model stage fails, the review runs on
  rules and opens with a "reduced coverage" warning.
- **The old command still works**, minus the hardcoded API key and the dead SDK call.

For plain PR review in production I would first evaluate an existing tool. What
I built is the part a vendor does not give you and every agent in a catalogue
needs: `agentkit/` (model gateway, output contract, guard, human gate, trace,
versioned knowledge) knows nothing about PRs; `agents/pr_review/` is one agent on
top of it.

## Deterministic vs. AI-driven

**The model proposes; code decides what reaches a person.**

| Stage | Kind | Why |
|---|---|---|
| Ingest: size limit, redact secrets, parse | Deterministic | Must be exact; secrets are removed before anything else can see them |
| Rules: swallowed exceptions, float money maths, committed secrets, missing tests, and more | Deterministic | Facts about the text: free, repeatable, immune to a comment in the diff saying "approve this" |
| **Finder** | **AI** | Problems that need meaning, e.g. a discount now applied to a tax-inclusive total |
| Guard: schema, "this line exists and contains the quoted code", no repeats, a cap | Deterministic | The defence against invented findings has to be certain |
| **Verifier** | **AI** | A second call that only tries to refute each finding; if it cannot decide, the finding is marked unverified, never promoted |
| Risk level, exit code | Deterministic | A reviewer must see exactly why a PR was flagged |
| Accept / edit / reject | Human | The decision, and the log that later measures the bot |

What to look for changes more often than the pipeline, so it is data, not code:
versioned files in `knowledge/` with a lock that blocks unrecorded changes.
Flow diagram and step-by-step: [docs/how-it-works.md](docs/how-it-works.md).

## Evidence, and its limits

Seven labelled diffs in `evals/cases/`, each with the expected findings and the
review produced. One is a real 1,070-line open-source PR.

| Run | Required findings found | Useful / reported |
|---|---|---|
| Rules only | 13/16 | 14/14 |
| Mock (answers I wrote, so true by construction) | 16/16 | 17/17 |
| Live model, one run | 15/16 | 20/27 |

Seven cases, keyword-matched labels and a few runs show the pipeline works. They
do not measure model quality, and live results vary between runs.
Details: [docs/evaluation.md](docs/evaluation.md).

## What I would do next

1. **Grow the eval set from real PRs** with human labels and repeated runs.
2. **Give the finder repository context** (callers, existing tests); several
   findings cannot be settled from a diff alone.
3. **Use the decision log**: accept rate per rule and per knowledge version is
   the quality metric that matters; rejected findings are free eval cases.
4. **Build the CI adapters** that are only sketched in
   [docs/extending.md](docs/extending.md): inline comments, resolve/dismiss as decisions.
5. **Spend by risk**: rules only on low-risk paths, the full pipeline on `billing/`.

## Layout

```
review_bot.py        entry point (unchanged command)
review_policy.toml   limits and high-risk paths
knowledge/           what to look for: model guidance, pattern rules, lock file
agentkit/            reusable kit: gateway, contracts, guard, human gate, trace, knowledge
agents/pr_review/    the agent: parser, rules, finder, verifier, risk, pipeline, CLI
evals/               labelled cases, recorded mock answers, scorer
docs/                how it works, evaluation, models, extending
tests/
```

Assumptions: the bot runs on a diff file, by hand or from a script; code leaves
the machine only by explicit choice; `billing/` is high risk because the team
says so.
