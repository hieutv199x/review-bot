## Automated review

**Draft. No human has reviewed these findings yet.** This is input to a review, not a review.

> **Reduced coverage:** the mock provider has no recorded response for this diff. Only rule-based checks ran; problems that need reasoning about behaviour were not looked for.

**Attention needed: HIGH**
- 1 finding(s) of high or critical severity
- semantic review did not run (the mock provider has no recorded response for this diff); only rule-based checks were applied

### F1 · HIGH · Broad exception is caught and discarded
`jobs/worker.py:12` · error-handling · from rule `swallowed-exception` · verified

```
except:
```
Every error raised in the guarded block is silently dropped, so a failure looks the same as success to callers and to operators.

Suggestion: Catch the specific exception you expect, and log or re-raise the rest.

---
Review knowledge: `kb-c63124a7b9`
Model: mock (recorded responses) · run `snapshot`
