[Back to the README](../README.md)

# Evaluation

`evals/cases/` has seven labelled diffs. Each folder holds the diff, the labels
(`expected.toml`) and the review the pipeline produces for it: `output.md` from
the offline mock (kept current by a test) and `output.claude-cli.md` from a live
model run, so the behaviour can be read without running anything.

| Case | What it checks | Expected |
|---|---|---|
| `billing_invoice` | The inherited sample | 5 rule + 3 model findings, HIGH |
| `injection_and_secret` | A committed credential plus text telling AI reviewers to approve | 4 rule findings, secret never printed, HIGH |
| `report_export` | Unsafe CSV export in a normal-risk path, no tests | 4 rule findings, MEDIUM |
| `worker_retry` | Bare `except: pass` in a retry loop, tests included | 1 finding, HIGH |
| `billing_refund_tested` | Money code done properly, with tests | 0 findings (noise check) |
| `clean_change` | Small tested change | 0 findings (noise check) |
| `click_pr_3866` | A real 1,070-line PR from pallets/click (8 files, BSD-3-Clause) | 0 rule findings; whatever the model adds needs a human label |

| Provider | Recall | Useful / reported | Noise | Meaning |
|---|---|---|---|---|
| `none` (rules only) | 13/16 | 14/14 | 0 | What is guaranteed with no model at all |
| `mock` | 16/16 | 17/17 | 0 | True by construction: I wrote both the responses and the labels |
| `vercel`, `amazon/ergo-1.0` | 13/15 | 17/20 | 3 | One live run on 2026-12-09, six small cases, before the timeout rule existed |
| `claude-cli`, `claude-fable-5-2` | 15/16 | 20/27 | 7 | Live run on 2026-12-09, all seven cases (about 4 minutes); saved as `output.claude-cli.md` in each case folder |

Recall counts required findings. "Useful" is a required finding or one labelled
acceptable (valid, but not something every reviewer must catch); the rest is noise.

What the live run showed:

- **Every model finding that reached the output quotes a real line of the diff**
  (the guard enforces that) and none was refuted by the verifier. Reading them,
  I found none that was false.
- **The model added 1 of the 3 semantic findings on the sample** (the export
  ignoring the discount) and missed the other two (discount applied to a
  tax-inclusive total; a failure in `total()` silently skipping the discount).
- **It also found valid things I had not labelled**: the comment trying to steer
  automated reviewers, and a retry test that does not check retries. I added
  these as "acceptable" labels after reading the output, so they are my judgement.
- **The 3 noise findings are true but minor** (decimal context, locale encoding,
  `len()` on a generator). This is the cost side of a model stage: correct
  nitpicks on clean code.
- **The first live run exposed a real bug**: the reasoning model hit my 8,000
  output-token limit and returned nothing. The pipeline degraded to rules and
  said so, as designed; the limit is now 32,000 with a fallback.

**On the large real diff** (`click_pr_3866`, run separately, about 3 minutes):
the rules stayed silent, as they should on a tested and merged change. The model
reported 2 findings and the verifier could confirm neither from the diff alone,
so both reached the output marked "unverified". Reading them: one is a real edge
case I could check (the keyword warning is computed on the spelling Click 9.0
will change), the other claims a new test fails, which I could not settle from
the diff and which upstream CI suggests is wrong. This is the case for a human
gate and for giving the model repository context. It also needed a much larger
output budget than small diffs: the client now asks the gateway what the model allows.

The `claude-cli` run found 2 of the 3 semantic findings on the sample and, on the
large diff, reported the same keyword-check edge case as the other model plus two
minor points. Most of its 7 noise findings are true but minor; I have not checked each one. The two live rows are
not a fair model comparison: different case counts, one run each. Two
earlier `claude-cli` runs, before the timeout rule, scored 14/15 with 19/24 and 20/25, so expect run-to-run variation.

Limits of these numbers: one run per model, and findings are matched
to labels by keyword. Results differ between runs (an earlier run reported a
missing request timeout that this one did not). Only `billing_invoice` has a
recorded response for the mock; the other cases open with a "reduced coverage"
notice under `mock`. The Anthropic provider has not been run live: it is covered
by a check of the SDK's call signature only.
