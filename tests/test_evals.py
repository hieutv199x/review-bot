import pytest

from agents.pr_review.diff_parser import parse_diff
from evals.run_eval import ROOT, case_dirs, render_case, run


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


@pytest.mark.parametrize("case_dir", case_dirs(), ids=lambda d: d.name)
def test_committed_output_matches_what_the_pipeline_produces(case_dir):
    """output.md is a readable sample of each case. Refresh with: python -m evals.run_eval --write-outputs"""
    assert (case_dir / "output.md").read_text(encoding="utf-8") == render_case(case_dir)


@pytest.mark.parametrize("name", ["report_export", "billing_refund_tested", "worker_retry", "clean_change"])
def test_hand_written_case_diffs_are_well_formed(name):
    text = (ROOT / "evals" / "cases" / name / "change.diff").read_text(encoding="utf-8")
    assert parse_diff(text).warnings == []


def test_every_case_folder_is_self_contained():
    for case_dir in case_dirs():
        assert {"change.diff", "expected.toml", "output.md"} <= {f.name for f in case_dir.iterdir()}, case_dir.name


def test_billing_invoice_case_is_the_inherited_sample():
    copy = (ROOT / "evals/cases/billing_invoice/change.diff").read_bytes()
    assert copy == (ROOT / "sample_diff.txt").read_bytes()
