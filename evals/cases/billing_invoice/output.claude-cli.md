## Automated review

**Draft. No human has reviewed these findings yet.** This is input to a review, not a review.

**Attention needed: HIGH**
- 3 finding(s) of high or critical severity
- touches high-risk path(s): billing/invoice.py
- the diff was malformed; line numbers are best-effort

### F1 · HIGH · Behaviour changes with no test changes in this diff
`billing/invoice.py:14` · testing · from rule `missing-tests` · verified

```
return subtotal * (1 + self.tax_rate) if self.tax_rate else subtotal
```
1 source file(s) change and no test file is touched, in a high-risk path. The diff alone cannot show whether existing tests cover the new behaviour.

Suggestion: Add tests for the changed behaviour, or point the reviewer at the ones that cover it.

### F2 · HIGH · Broad exception is caught and discarded
`billing/invoice.py:35` · error-handling · from rule `swallowed-exception` · verified

```
except Exception:
```
Every error raised in the guarded block is silently dropped, so a failure looks the same as success to callers and to operators.

Suggestion: Catch the specific exception you expect, and log or re-raise the rest.

### F3 · HIGH · export_csv writes self.total() and ignores total_override, so discounted invoices are exported at the undiscounted amount
`billing/invoice.py:40` · data-integrity · from llm · verified

```
f.write(f"invoice_id,total\n{self.id},{self.total()}\n")
```
apply_discount stores the discounted amount in self.total_override, but total() never consults it. The new export calls self.total() directly, so the CSV shows the full taxed amount for any invoice with a discount. Whatever consumes the CSV (accounting, reconciliation) sees a different number from the one the customer is charged.

Suggestion: Use one accessor for the payable amount, e.g. `self.total_override if self.total_override is not None else self.total()`, and use it in the export and every other consumer.

### F4 · MEDIUM · Money arithmetic without Decimal or explicit rounding
`billing/invoice.py:14` · correctness · from rule `float-money` · verified

```
return subtotal * (1 + self.tax_rate) if self.tax_rate else subtotal
```
2 added line(s) in a money-tagged path multiply or divide amounts with no Decimal or rounding in sight. Binary floats drift by fractions of a cent.

Suggestion: Use Decimal and quantize to the currency's minor unit at a defined point.

### F5 · MEDIUM · total() silently changes from a pre-tax subtotal to a tax-inclusive amount for all existing callers
`billing/invoice.py:14` · correctness · from llm · verified

```
return subtotal * (1 + self.tax_rate) if self.tax_rate else subtotal
```
total() used to return the pre-tax subtotal and now returns the taxed amount. Any existing caller that adds tax to total() itself will now tax twice. apply_discount is also affected: total_override is now tax-inclusive, so code that applies tax to the override will overcharge. The diff updates no callers, so this is a risk to check rather than a confirmed break.

Suggestion: Keep total() as it was and add explicit subtotal() and total_with_tax() methods, or audit every caller of total() and total_override. Define the tax/discount order in one place.

### F6 · MEDIUM · File opened for writing at a caller-supplied path ('path')
`billing/invoice.py:39` · security · from rule `unvalidated-file-write` · verified

```
with open(path, "w") as f:
```
The destination comes from a variable and nothing in the change restricts it, so a caller can overwrite any file the process can write.

Suggestion: Resolve the path against an allowed directory, or accept a file object.

### F7 · LOW · CSV row built by string formatting
`billing/invoice.py:40` · data-integrity · from rule `manual-csv` · verified

```
f.write(f"invoice_id,total\n{self.id},{self.total()}\n")
```
Values containing a comma, quote or newline will corrupt the row, and a value starting with '=' is executed as a formula by spreadsheet tools.

Suggestion: Use csv.writer, and open the file with newline='' and an explicit encoding.

---
Diff warning: billing/invoice.py: hunk header '@@ -12,7 +12,7 @@' declares 7 old / 7 new lines but 4 / 4 were found; line numbers are best-effort
Diff warning: billing/invoice.py: hunk header '@@ -30,6 +30,15 @@' declares 6 old / 15 new lines but 5 / 12 were found; line numbers are best-effort
Review knowledge: `kb-c63124a7b9` (guidance used: money-handling@v1)
Model: claude-fable-5-2 via Claude Code CLI · run `snapshot`
