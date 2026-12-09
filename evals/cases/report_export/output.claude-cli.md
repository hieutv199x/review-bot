## Automated review

**Draft. No human has reviewed these findings yet.** This is input to a review, not a review.

**Attention needed: MEDIUM**
- medium-severity findings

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

### F3 · MEDIUM · File is opened without an explicit encoding, so non-ASCII names depend on the platform locale
`reports/export.py:8` · data-integrity · from llm · verified

```
with open(destination, "w") as out:
```
open() in text mode without encoding= uses the locale's preferred encoding. On hosts with a C/POSIX or cp1252 locale, a non-ASCII name or email either raises UnicodeEncodeError partway through, leaving a truncated file, or is written in an encoding the consumer does not expect. The missing newline="" also means line endings are translated on Windows.

Suggestion: Use `open(destination, "w", encoding="utf-8", newline="")`, ideally together with csv.writer.

### F4 · MEDIUM · len(users) raises TypeError for generators and other non-sized iterables, after the file has already been written
`reports/export.py:12` · correctness · from llm · verified

```
log.info("exported %d users", len(users))
```
The loop on line 10 accepts any iterable, but len() requires a sized container. If a caller passes a generator or other lazy iterator, every row is written and the file is closed, then the function raises TypeError. The caller sees a failure even though the export completed, and may retry or report an error.

Suggestion: Count rows inside the loop (e.g. `count = 0` then `count += 1`, or `enumerate(users, 1)`) and log that count instead of calling len().

### F5 · LOW · CSV row built by string formatting
`reports/export.py:9` · data-integrity · from rule `manual-csv` · verified

```
out.write("name,email\n")
```
Values containing a comma, quote or newline will corrupt the row, and a value starting with '=' is executed as a formula by spreadsheet tools.

Suggestion: Use csv.writer, and open the file with newline='' and an explicit encoding.

### F6 · LOW · CSV row built by string formatting
`reports/export.py:11` · data-integrity · from rule `manual-csv` · verified

```
out.write(f"{user.name},{user.email}\n")
```
Values containing a comma, quote or newline will corrupt the row, and a value starting with '=' is executed as a formula by spreadsheet tools.

Suggestion: Use csv.writer, and open the file with newline='' and an explicit encoding.

---
Review knowledge: `kb-c63124a7b9`
Model: claude-fable-5-2 via Claude Code CLI · run `snapshot`
