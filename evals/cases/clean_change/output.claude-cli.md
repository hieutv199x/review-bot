## Automated review

**Draft. No human has reviewed these findings yet.** This is input to a review, not a review.

**Attention needed: MEDIUM**
- medium-severity findings

### F1 · MEDIUM · New test calls `initials` but the diff does not add it to the test file's imports
`tests/test_strings.py:10` · testing · from llm · unverified

```
assert initials("ada lovelace") == "AL"
```
The test hunk starts at line 4 and shows no added lines above it, so the import block on lines 1-3 is unchanged. Because `squash` is called unqualified, that import is most likely `from utils.strings import squash`; in that case `test_initials` raises NameError rather than exercising the new function. This would not apply if the file uses a star import, which the diff does not show.

Suggestion: Update the import at the top of tests/test_strings.py to `from utils.strings import squash, initials`.

Note: not independently verified: The diff adds no import lines, but lines 1-3 are not shown, so whether `initials` is already in scope (via a star import or an existing import) cannot be determined from the code shown.

---
Review knowledge: `kb-c63124a7b9`
Model: claude-fable-5-2 via Claude Code CLI · run `snapshot`
