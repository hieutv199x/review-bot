## Automated review

**Draft. No human has reviewed these findings yet.** This is input to a review, not a review.

> **Reduced coverage:** the mock provider has no recorded response for this diff. Only rule-based checks ran; problems that need reasoning about behaviour were not looked for.

**Attention needed: MEDIUM**
- medium-severity findings
- semantic review did not run (the mock provider has no recorded response for this diff); only rule-based checks were applied

### F1 · MEDIUM · Behaviour changes with no test changes in this diff
`reports/export.py:7` · testing · from rule `missing-tests` · verified

```
def export_users_csv(users, destination):
```
1 source file(s) change and no test file is touched. The diff alone cannot show whether existing tests cover the new behaviour.

Suggestion: Add tests for the changed behaviour, or point the reviewer at the ones that cover it.

### F2 · MEDIUM · File opened for writing at a caller-supplied path ('destination')
`reports/export.py:8` · security · from rule `unvalidated-file-write` · verified

```
with open(destination, "w") as out:
```
The destination comes from a variable and nothing in the change restricts it, so a caller can overwrite any file the process can write.

Suggestion: Resolve the path against an allowed directory, or accept a file object.

### F3 · LOW · CSV row built by string formatting
`reports/export.py:9` · data-integrity · from rule `manual-csv` · verified

```
out.write("name,email\n")
```
Values containing a comma, quote or newline will corrupt the row, and a value starting with '=' is executed as a formula by spreadsheet tools.

Suggestion: Use csv.writer, and open the file with newline='' and an explicit encoding.

### F4 · LOW · CSV row built by string formatting
`reports/export.py:11` · data-integrity · from rule `manual-csv` · verified

```
out.write(f"{user.name},{user.email}\n")
```
Values containing a comma, quote or newline will corrupt the row, and a value starting with '=' is executed as a formula by spreadsheet tools.

Suggestion: Use csv.writer, and open the file with newline='' and an explicit encoding.

---
Review knowledge: `kb-c63124a7b9`
Model: mock (recorded responses) · run `snapshot`
