# Review knowledge

What the reviewer looks for, kept as data so it can change often without
touching code. One entry per file.

| Folder | What an entry is | Read by |
|---|---|---|
| `skills/<id>.md` | Guidance for the model, shown only when a changed file matches `applies_to` | The Finder (AI) |
| `rules/<id>.toml` | An exact check: a pattern on added lines, with an optional `unless` | Code, no model |
| `knowledge.lock` | Version and content hash of every entry | `check`, and reviewers of a PR |

Checks that need logic (not just a pattern) stay as functions in
`agents/pr_review/rules.py`.

## Changing knowledge

1. Edit or add one file. Keep a skill under 1,500 characters; split it if it grows.
2. Raise `version` and add a line at the top of `changes`:
   `"v2 2026-12-10: what changed and why"`.
3. Run `python -m agentkit.knowledge lock`. It refuses if content changed without
   a version bump.
4. If the entry lists `evals`, run them: `python -m evals.run_eval --case <name>`.
   Add a case when the change teaches the reviewer something new.
5. Open a pull request. The diff shows the entry and one line of `knowledge.lock`.

To retire an entry, delete its file and run `lock`. Git keeps the history.

## Commands

```bash
python -m agentkit.knowledge check                    # CI gate: valid and locked
python -m agentkit.knowledge list                     # every entry, its version and last change
python -m agentkit.knowledge which billing/invoice.py # what applies to a path
```

## Tracing a review back to its knowledge

Every review prints `Review knowledge: kb-…` and the skills it showed the model
(`money-handling@v1`). The same fingerprint is in the JSON output and the run
trace, so a surprising finding can be tied to the exact knowledge version that
produced it.
