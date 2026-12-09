from evals.run_eval import run


def test_recorded_eval_has_no_misses_noise_or_violations():
    scores, ok = run("mock")
    assert ok
    assert all(not s.missed and not s.noise and not s.violations for s in scores)


def test_rules_alone_catch_every_deterministic_label_and_add_no_noise():
    scores, ok = run("none")
    assert ok
    assert all(not s.noise for s in scores)
    billing = next(s for s in scores if s.name == "billing_invoice")
    assert (billing.found, billing.expected) == (5, 8)  # the other three need the model
