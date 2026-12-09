## Automated review

**Draft. No human has reviewed these findings yet.** This is input to a review, not a review.

**Attention needed: HIGH**
- 1 finding(s) of high or critical severity

### F1 · HIGH · Broad exception is caught and discarded
`jobs/worker.py:12` · error-handling · from rule `swallowed-exception` · verified

```
except:
```
Every error raised in the guarded block is silently dropped, so a failure looks the same as success to callers and to operators.

Suggestion: Catch the specific exception you expect, and log or re-raise the rest.

### F2 · MEDIUM · Every failure now re-runs job.execute(), including partial and non-transient ones
`jobs/worker.py:10` · data-integrity · from llm · verified

```
job.execute()
```
Before this change an exception propagated after a single execution. Now any exception triggers up to two more full executions. If a job fails after performing some side effects (rows written, messages sent, charges made), those effects are repeated up to three times. Deterministic failures such as programming errors are also retried pointlessly.

Suggestion: Retry only on a specific transient error type (e.g. a RetryableError or network/timeout exceptions), and let other exceptions propagate. Alternatively, require jobs to be idempotent and document that.

### F3 · MEDIUM · Backoff sleep also runs after the final failed attempt
`jobs/worker.py:14` · correctness · from llm · verified

```
time.sleep(2 ** attempt)
```
The sleep sits unconditionally at the end of the loop body, so after the third failure the worker still blocks for 2**2 = 4 seconds before returning False. Every permanently failing job costs 7 seconds in total instead of 3, and the last 4 seconds hold up the worker for no retry.

Suggestion: Skip the sleep on the last iteration, e.g. `if attempt < 2: time.sleep(2 ** attempt)`, or sleep at the top of the loop when `attempt > 0`.

### F4 · MEDIUM · Retry test does not check the attempt count and sleeps for real
`tests/test_worker.py:8` · testing · from llm · unverified

```
assert run(FailingJob()) is False
```
The test is named for three retries but only asserts that the result is False. It would pass equally with one attempt or ten, so the retry behaviour is unverified. Because time.sleep is not patched, the test also adds about 7 seconds (1+2+4) of wall-clock time to the suite.

Suggestion: Patch `time.sleep`, have FailingJob count its calls, and assert the count is 3. Optionally assert the sleep arguments, and add a case that fails once and then succeeds.

Note: not independently verified: The diff confirms the test only asserts the result is False and never checks an attempt count, but the claim that it really sleeps for about 7 seconds (1+2+4) depends on the implementation of run() and on any fixtures patching time.sleep, none of which is shown.

---
Review knowledge: `kb-c63124a7b9`
Model: claude-fable-5-2 via Claude Code CLI · run `snapshot`
