+++
id = "money-handling"
version = 1
title = "Code that computes what customers are charged"
applies_to = ["billing/*"]
evals = ["billing_invoice", "billing_refund_tested"]
changes = [
  "v1 2026-12-09: moved from the per-path instructions in review_policy.toml",
]
+++
This code computes amounts customers are charged. Check the order of tax and
discount, rounding, whether every consumer of a total sees the same number,
and whether a failure can silently change what a customer pays.
