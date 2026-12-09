import pytest

from agentkit.contracts import ContractError, finding_from_untrusted
from agentkit.guard import GuardError, check_findings, parse_json_object
from agents.pr_review.anchoring import make_anchor, make_duplicate_check
from agents.pr_review.diff_parser import parse_diff
from agents.pr_review.rules import run_rules

from .helpers import POLICY, SAMPLE

DIFF = parse_diff(SAMPLE)
RULES = run_rules(DIFF, POLICY)


def item(**overrides):
    base = {
        "file": "billing/invoice.py",
        "line": 14,
        "severity": "high",
        "category": "correctness",
        "title": "Discount is applied after tax",
        "rationale": "total() now includes tax.",
        "evidence": "return subtotal * (1 + self.tax_rate) if self.tax_rate else subtotal",
    }
    return {**base, **overrides}


def check(items, limit=8):
    return check_findings(
        {"findings": items},
        source="llm",
        anchor=make_anchor(DIFF),
        duplicate_of=make_duplicate_check(RULES),
        max_findings=limit,
    )


def test_parse_accepts_plain_fenced_and_wrapped_json():
    assert parse_json_object('{"findings": []}') == {"findings": []}
    assert parse_json_object('```json\n{"findings": []}\n```') == {"findings": []}
    assert parse_json_object('Here you go: {"findings": []} hope it helps') == {"findings": []}


@pytest.mark.parametrize("raw", ["", "I found nothing.", "[1, 2]", '{"findings": '])
def test_parse_rejects_non_objects(raw):
    with pytest.raises(GuardError):
        parse_json_object(raw)


def test_missing_findings_list_is_a_guard_error():
    with pytest.raises(GuardError):
        check_findings({"result": "ok"}, source="llm", anchor=lambda f: None, duplicate_of=lambda f: None, max_findings=5)


@pytest.mark.parametrize(
    "bad",
    [
        {"line": "14"},
        {"line": 0},
        {"line": True},
        {"severity": "blocker"},
        {"category": "vibes"},
        {"title": "  "},
        {"evidence": "x" * 5000},
    ],
)
def test_contract_violations_are_rejected(bad):
    with pytest.raises(ContractError):
        finding_from_untrusted(item(**bad), source="llm")


def test_valid_finding_is_kept_as_proposed():
    kept, dropped = check([item()])
    assert len(kept) == 1 and dropped == []
    assert kept[0].status == "proposed" and kept[0].source == "llm"


def test_finding_about_absent_code_is_dropped():
    kept, dropped = check([item(line=58, evidence="def refund(self, amount):")])
    assert kept == [] and dropped[0].stage == "anchor"


def test_unknown_file_is_dropped():
    kept, dropped = check([item(file="billing/tax.py")])
    assert kept == [] and "not in the diff" in dropped[0].reason


def test_wrong_line_is_corrected_when_the_quote_is_unambiguous():
    kept, _ = check([item(line=13)])
    assert kept[0].line == 14 and "corrected from 13 to 14" in kept[0].note


def test_quote_that_matches_nothing_is_dropped():
    kept, dropped = check([item(evidence="return subtotal / self.tax_rate")])
    assert kept == [] and dropped[0].stage == "anchor"


def test_repeat_of_a_rule_finding_is_dropped_but_a_different_point_on_the_same_line_is_kept():
    repeat = item(line=35, category="error-handling", title="Exceptions are swallowed", evidence="except Exception:")
    different = item(line=40, title="Export ignores total_override", rationale="Uses total().", evidence="f.write(")
    kept, dropped = check([repeat, different])
    assert [f.line for f in kept] == [40]
    assert dropped[0].stage == "duplicate"


def test_findings_over_the_cap_are_dropped_lowest_severity_first():
    kept, dropped = check([item(severity="low", title="a"), item(severity="critical", title="b")], limit=1)
    assert [f.severity for f in kept] == ["critical"]
    assert dropped[0].stage == "cap"


def test_one_bad_item_does_not_sink_the_rest():
    kept, dropped = check(["nonsense", item()])
    assert len(kept) == 1 and dropped[0].stage == "contract"
