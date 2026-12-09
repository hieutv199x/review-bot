[Back to the README](../README.md)

# Extending it

## Running in CI

The CLI already has what a pipeline needs: it reads a diff from stdin, prints
markdown or JSON, and `--fail-on <severity>` turns findings into an exit code.
Nothing in the core knows about a Git host, so each integration is a thin
wrapper that does three things: produce the diff, run the bot, post the result.
The two jobs below are sketches; I have not run them on a hosted runner.

GitHub Actions:

```yaml
# .github/workflows/review.yml
on: pull_request
permissions: { contents: read, pull-requests: write }
jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: { fetch-depth: 0 }
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: |
          git diff origin/${{ github.base_ref }}...HEAD \
            | python review_bot.py - --provider none --fail-on critical > review.md
      - if: always()
        run: gh pr comment ${{ github.event.pull_request.number }} --body-file review.md
        env: { GH_TOKEN: "${{ github.token }}" }
```

GitLab CI:

```yaml
# .gitlab-ci.yml
review:
  image: python:3.12
  rules: [{ if: $CI_PIPELINE_SOURCE == "merge_request_event" }]
  script:
    - git fetch origin $CI_MERGE_REQUEST_TARGET_BRANCH_NAME
    - git diff origin/$CI_MERGE_REQUEST_TARGET_BRANCH_NAME...HEAD
        | python review_bot.py - --provider none --format json --fail-on critical > review.json
  artifacts: { when: always, paths: [review.json, runs/] }
```

Choices that matter more than the YAML:

- **Two levels of gate.** Rule findings are exact, so `--provider none --fail-on
  critical` is safe to make blocking (a committed secret should stop a merge).
  Model findings are advisory: post them as a comment, never fail the build on them.
- **The human gate moves into the platform.** In CI nobody is at a terminal, so
  accept and reject become the reviewer resolving or dismissing a comment thread.
  A small adapter would map those events onto the same `decisions.jsonl` records.
- **Inline comments.** Every finding carries `file` and `line`, which is what the
  GitHub review API and GitLab discussions API need to pin a comment to a line.
  `--format json` is the input for that adapter; markdown is the fallback.
- **Secrets and data.** The model key is a masked CI variable, and the model stage
  stays off for forks and for repositories whose code may not leave the network.
- **Other hosts** (Bitbucket, Azure DevOps, a pre-commit hook) need only a new
  wrapper. The pipeline and its tests do not change.

## Updating what the reviewer knows

What a reviewer should look for changes far more often than the pipeline does,
so it is kept apart from the code, as a small knowledge base in `knowledge/`:

```
knowledge/
  skills/money-handling.md              guidance for the model, by path
  skills/schema-migrations.md
  rules/http-call-without-timeout.toml  an exact check written as a pattern
  knowledge.lock                        version + content hash of every entry
  README.md                             how to change it
```

| What changes | Where | Needs code? | Safety net |
|---|---|---|---|
| "In this area, check X" | A skill file in `knowledge/skills/` | No | Lock + the evals the skill names |
| A new exact check that is a pattern | A rule file in `knowledge/rules/` | No | Lock + an eval case |
| A new exact check that needs logic | A function in `rules.py` | Yes | Unit test + an eval case |
| "This path is high risk", limits | `review_policy.toml` | No | Reviewed like code |
| How the model is asked | Prompts in `finder.py` / `verifier.py`, each with a version | Yes | Eval run before and after |

What makes frequent change manageable:

- **One entry per file**, each with an id, a version and a dated change note, so a
  pull request shows exactly one thing changing.
- **A lock file.** `python -m agentkit.knowledge check` fails if any entry's
  content changed without a version bump, or if the lock is out of date. It runs
  in the test suite, so it gates every pull request.
- **Validation on load.** A bad entry (wrong id, invalid pattern, guidance over
  1,500 characters, an eval name that does not exist) stops the run with the
  file and the reason, instead of being silently ignored.
- **Only relevant guidance reaches the model.** Skills are chosen by path, so
  the prompt does not grow with the knowledge base.
- **Every review names its knowledge version.** The output, the JSON and the
  trace carry a fingerprint such as `kb-c63124a7b9` and the skills used
  (`money-handling@v1`), so a finding can be tied to the knowledge that produced it.

The first pattern rule came from the eval itself: two live model runs reported a
`requests` call with no timeout, which is exact enough for a rule, so it became
`http-call-without-timeout` and the model no longer needs to find it.

The loop that keeps it improving uses data the tool already records:

1. A reviewer **rejects** a finding: it becomes a `must_not_find` eval case, and if
   it came from a rule, the rule is too broad.
2. A reviewer **catches something the bot missed**: it becomes a `must_find` case,
   then a pattern rule if it is exact, or a skill if it needs judgement.
3. **Any change to knowledge, rules or prompts runs `python -m evals.run_eval` in CI**
   and is blocked if recall on deterministic cases drops or noise appears. Without
   this gate, "improving the prompt" is guesswork.

Not built: owners per entry, a draft state for trying a skill before it is
active, and accept-rate per skill version from the decision log. The skill files
could also be exported to the instruction formats hosted reviewers read, so a
team that adopts a vendor tool keeps one source of truth.
