## Automated review

**Draft. No human has reviewed these findings yet.** This is input to a review, not a review.

**Attention needed: HIGH**
- medium-severity findings
- touches high-risk path(s): billing/refund.py

### F1 · MEDIUM · Refund rounding relies on the ambient decimal context (half-even by default), so partial refunds can sum to more or less than the invoice total.
`billing/refund.py:10` · correctness · from llm · verified

```
return (total * fraction).quantize(CENT)
```
quantize(CENT) is called without a rounding argument, so it uses the current decimal context, which defaults to ROUND_HALF_EVEN and can be changed by other code in the process. Each partial refund is rounded independently: two 0.5 refunds of 10.03 each give 5.02, totalling 10.04 and over-refunding by a cent, while two 0.5 refunds of 10.01 give 5.00 each and leave a cent unrefunded. The test at tests/test_refund.py line 9 pins the 5.005 -> 5.00 result without stating that this mode is intended or that it matches how the charge was rounded.

Suggestion: Pass the rounding mode explicitly, matching the one used when charging (e.g. quantize(CENT, rounding=ROUND_HALF_UP)). For multiple partial refunds, compute the last one as the remainder (total minus already refunded) or cap cumulative refunds at the total.

---
Review knowledge: `kb-c63124a7b9` (guidance used: money-handling@v1)
Model: claude-fable-5-2 via Claude Code CLI · run `snapshot`
