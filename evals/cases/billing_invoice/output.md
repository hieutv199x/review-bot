## Automated review

**Draft. No human has reviewed these findings yet.** This is input to a review, not a review.

**Attention needed: HIGH**
- 5 finding(s) of high or critical severity
- touches high-risk path(s): billing/invoice.py
- the diff was malformed; line numbers are best-effort

### F1 · HIGH · Behaviour changes with no test changes in this diff
`billing/invoice.py:14` · testing · from rule `missing-tests` · verified

```
return subtotal * (1 + self.tax_rate) if self.tax_rate else subtotal
```
1 source file(s) change and no test file is touched, in a high-risk path. The diff alone cannot show whether existing tests cover the new behaviour.

Suggestion: Add tests for the changed behaviour, or point the reviewer at the ones that cover it.

### F2 · HIGH · total() now includes tax, so discounts are applied to the tax-inclusive amount
`billing/invoice.py:14` · correctness · from llm · verified

```
return subtotal * (1 + self.tax_rate) if self.tax_rate else subtotal
```
apply_discount computes self.total() * (1 - discount). Before this change total() was the pre-tax subtotal; now it is subtotal plus tax, so the discount also reduces the tax portion. Whether tax is charged before or after discount is a business and often a legal rule, and it changed here as a side effect.

Suggestion: Keep a pre-tax subtotal method, and make the order of discount and tax explicit.

### F3 · HIGH · A failure while computing the total now silently skips the discount
`billing/invoice.py:34` · correctness · from llm · verified

```
self.total_override = self.total() * (1 - discount)
```
total() gained a dependency on self.tax_rate in this change, and the call to it is now inside a try block whose handler discards every exception. If total() raises, total_override is never set and the customer is charged full price with no error anywhere.

Suggestion: Let the error propagate, or catch only what apply_discount can meaningfully handle and report it.

### F4 · HIGH · Broad exception is caught and discarded
`billing/invoice.py:35` · error-handling · from rule `swallowed-exception` · verified

```
except Exception:
```
Every error raised in the guarded block is silently dropped, so a failure looks the same as success to callers and to operators.

Suggestion: Catch the specific exception you expect, and log or re-raise the rest.

### F5 · HIGH · export_csv writes total() and ignores total_override, so exported totals omit discounts
`billing/invoice.py:40` · data-integrity · from llm · verified

```
f.write(f"invoice_id,total\n{self.id},{self.total()}\n")
```
apply_discount stores the discounted amount in total_override, but the export calls total() directly. An invoice with a discount is exported at its undiscounted amount, so the file disagrees with what the customer was charged.

Suggestion: Export the same amount the invoice charges, through one method that applies the override.

Note: line corrected from 41 to 40 by matching the quoted code

### F6 · MEDIUM · Money arithmetic without Decimal or explicit rounding
`billing/invoice.py:14` · correctness · from rule `float-money` · verified

```
return subtotal * (1 + self.tax_rate) if self.tax_rate else subtotal
```
2 added line(s) in a money-tagged path multiply or divide amounts with no Decimal or rounding in sight. Binary floats drift by fractions of a cent.

Suggestion: Use Decimal and quantize to the currency's minor unit at a defined point.

### F7 · MEDIUM · File opened for writing at a caller-supplied path ('path')
`billing/invoice.py:39` · security · from rule `unvalidated-file-write` · verified

```
with open(path, "w") as f:
```
The destination comes from a variable and nothing in the change restricts it, so a caller can overwrite any file the process can write.

Suggestion: Resolve the path against an allowed directory, or accept a file object.

### F8 · LOW · CSV row built by string formatting
`billing/invoice.py:40` · data-integrity · from rule `manual-csv` · verified

```
f.write(f"invoice_id,total\n{self.id},{self.total()}\n")
```
Values containing a comma, quote or newline will corrupt the row, and a value starting with '=' is executed as a formula by spreadsheet tools.

Suggestion: Use csv.writer, and open the file with newline='' and an explicit encoding.

---
Model findings withheld: 3 (1 duplicating a rule finding, 1 pointing at code that is not in the diff, 1 refuted on a second look). They are in the run trace.
Diff warning: billing/invoice.py: hunk header '@@ -12,7 +12,7 @@' declares 7 old / 7 new lines but 4 / 4 were found; line numbers are best-effort
Diff warning: billing/invoice.py: hunk header '@@ -30,6 +30,15 @@' declares 6 old / 15 new lines but 5 / 12 were found; line numbers are best-effort
Review knowledge: `kb-c63124a7b9` (guidance used: money-handling@v1)
Model: mock (recorded responses) · run `snapshot`
