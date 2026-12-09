from agents.pr_review.diff_parser import parse_diff
from agents.pr_review.ingest import redact_secrets
from agents.pr_review.policy import Policy
from agents.pr_review.rules import run_rules

from .helpers import POLICY, SAMPLE, diff_for


def rule_ids(diff_text, policy=POLICY):
    return [f.source.removeprefix("rule:") for f in run_rules(parse_diff(diff_text), policy)]


def test_sample_rule_findings():
    findings = {f.source: f for f in run_rules(parse_diff(SAMPLE), POLICY)}
    assert set(findings) == {
        "rule:swallowed-exception",
        "rule:float-money",
        "rule:unvalidated-file-write",
        "rule:manual-csv",
        "rule:missing-tests",
    }
    assert findings["rule:swallowed-exception"].line == 35
    assert findings["rule:missing-tests"].severity == "high"  # billing is a high-risk path
    assert all(f.status == "verified" for f in findings.values())


def test_handled_or_narrow_exceptions_are_not_flagged():
    handled = diff_for("tests/test_a.py", ["try:", "    run()", "except Exception:", "    log.exception('x')"])
    narrow = diff_for("tests/test_a.py", ["try:", "    run()", "except KeyError:", "    pass"])
    assert rule_ids(handled) == []
    assert rule_ids(narrow) == []


def test_bare_except_pass_is_flagged():
    assert "swallowed-exception" in rule_ids(diff_for("tests/test_a.py", ["try:", "    run()", "except:", "    pass"]))


def test_float_money_only_applies_to_money_paths_and_respects_decimal():
    line = ["total = price * qty"]
    assert "float-money" in rule_ids(diff_for("billing/x.py", line))
    assert "float-money" not in rule_ids(diff_for("reports/x.py", line))
    assert "float-money" not in rule_ids(diff_for("billing/x.py", ["total = Decimal(price) * qty"]))


def test_literal_write_path_and_read_mode_are_not_flagged():
    assert "unvalidated-file-write" not in rule_ids(diff_for("a.py", ['open("out.txt", "w")', 'open(path, "r")']))
    assert "unvalidated-file-write" in rule_ids(diff_for("a.py", ['open(self.target, "wb")']))


def test_missing_tests_is_silent_when_tests_change():
    both = diff_for("app/a.py", ["x = 1"]) + diff_for("tests/test_a.py", ["assert x == 1"])
    assert "missing-tests" not in rule_ids(both)
    assert rule_ids(diff_for("docs/readme.md", ["hello"])) == []


def test_secret_is_redacted_and_flagged():
    text, count = redact_secrets(diff_for("tests/test_a.py", ['API_KEY = "abcd1234efgh5678"']))
    assert count == 1 and "abcd1234efgh5678" not in text
    assert "hardcoded-secret" in rule_ids(text)


def test_rules_can_be_disabled_in_policy():
    policy = Policy(disabled_rules=["missing-tests"])
    assert "missing-tests" not in rule_ids(diff_for("app/a.py", ["x = 1"]), policy)
