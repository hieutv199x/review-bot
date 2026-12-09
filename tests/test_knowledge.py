import shutil

import pytest

from agentkit.knowledge import KnowledgeError, load_knowledge, lock_problems, main, read_lock
from agents.pr_review.diff_parser import parse_diff
from agents.pr_review.finder import build_user_prompt
from agents.pr_review.policy import PolicyError, load_policy
from agents.pr_review.rules import run_rules
from evals.run_eval import case_dirs

from .helpers import POLICY, ROOT, SAMPLE, diff_for

KNOWLEDGE = ROOT / "knowledge"


@pytest.fixture
def copy(tmp_path):
    shutil.copytree(KNOWLEDGE, tmp_path / "knowledge")
    return tmp_path / "knowledge"


def edit(file, old, new):
    text = file.read_text(encoding="utf-8")
    assert old in text
    file.write_text(text.replace(old, new), encoding="utf-8")


# --- the repository's own knowledge: this is the gate a pull request has to pass ---


def test_repository_knowledge_is_valid_and_locked():
    knowledge = load_knowledge(KNOWLEDGE)
    assert lock_problems(knowledge, read_lock(KNOWLEDGE)) == ([], [])


def test_every_eval_a_knowledge_entry_names_exists():
    cases = {d.name for d in case_dirs()}
    for entry in load_knowledge(KNOWLEDGE).entries():
        assert set(entry.evals) <= cases, entry.id


# --- change management ---


def test_changing_content_without_raising_the_version_is_blocked(copy):
    edit(copy / "skills/money-handling.md", "rounding", "rounding mode")
    blocking, pending = lock_problems(load_knowledge(copy), read_lock(copy))
    assert "money-handling" in blocking[0] and "raise it to v2" in blocking[0] and pending == []
    assert main(["check", "--dir", str(copy)]) == 1
    assert main(["lock", "--dir", str(copy)]) == 1  # lock refuses to paper over it


def test_a_version_bump_with_a_change_note_is_accepted_and_changes_the_fingerprint(copy):
    before = load_knowledge(copy).fingerprint
    skill = copy / "skills/money-handling.md"
    edit(skill, "rounding", "rounding mode")
    edit(skill, "version = 1", "version = 2")
    edit(skill, "changes = [", 'changes = [\n  "v2 2026-12-10: say rounding mode",')
    blocking, pending = lock_problems(load_knowledge(copy), read_lock(copy))
    assert blocking == [] and pending == ["money-handling: v1 -> v2"]
    assert main(["check", "--dir", str(copy)]) == 1  # not locked yet
    assert main(["lock", "--dir", str(copy)]) == 0
    assert main(["check", "--dir", str(copy)]) == 0
    assert load_knowledge(copy).fingerprint != before


def test_added_and_removed_entries_show_up_as_pending(copy):
    (copy / "skills/schema-migrations.md").unlink()
    edit_target = copy / "skills/new-thing.md"
    edit_target.write_text(
        '+++\nid = "new-thing"\nversion = 1\ntitle = "T"\napplies_to = ["*.py"]\n'
        'changes = ["v1 2026-12-10: first"]\n+++\nLook at X.\n',
        encoding="utf-8",
    )
    _, pending = lock_problems(load_knowledge(copy), read_lock(copy))
    assert pending == ["new-thing: new at v1", "schema-migrations: removed"]


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('id = "money-handling"', 'id = "money"', "must match the file name"),
        ("version = 1", "version = 2", "first change entry must describe v2"),
        ('applies_to = ["billing/*"]', "applies_to = []", "applies_to"),
        ("This code computes", "x" * 2000, "limit is 1500"),
        ('evals = ["billing_invoice", "billing_refund_tested"]', "evals = 3", "evals must be a list"),
    ],
)
def test_invalid_skills_are_reported_with_the_file_and_the_reason(copy, old, new, message):
    edit(copy / "skills/money-handling.md", old, new)
    with pytest.raises(KnowledgeError, match=message) as error:
        load_knowledge(copy)
    assert "skills/money-handling.md" in str(error.value)


def test_invalid_pattern_rules_are_reported(copy):
    rule = copy / "rules/http-call-without-timeout.toml"
    edit(rule, 'severity = "medium"', 'severity = "scary"')
    edit(rule, "unless = '\\btimeout\\s*='", "unless = '('")
    with pytest.raises(KnowledgeError) as error:
        load_knowledge(copy)
    assert "severity must be one of" in str(error.value) and "unless is not a valid regular expression" in str(error.value)


# --- knowledge in use ---


def titles(text, policy=POLICY):
    return [f.title for f in run_rules(parse_diff(text), policy)]


def test_pattern_rule_fires_on_a_call_without_a_timeout():
    assert "HTTP request has no timeout" in titles(diff_for("svc/api.py", ["r = requests.get(url)"]))


def test_pattern_rule_reads_the_whole_call_including_continuation_lines():
    call = ["r = requests.post(", "    url,", "    json=body,", "    timeout=5,", ")"]
    assert "HTTP request has no timeout" not in titles(diff_for("svc/api.py", call))
    assert "HTTP request has no timeout" in titles(diff_for("svc/api.py", [*call[:3], ")", "timeout = 5"]))


def test_pattern_rule_skips_tests_and_other_file_types_and_can_be_disabled(copy):
    line = ["r = requests.get(url)"]
    assert titles(diff_for("tests/test_api.py", line)) == []
    assert "HTTP request has no timeout" not in titles(diff_for("docs/notes.md", line))

    policy_file = copy.parent / "policy.toml"
    policy_file.write_text('[knowledge]\ndir = "knowledge"\n[rules]\ndisabled = ["http-call-without-timeout"]\n')
    assert "HTTP request has no timeout" not in titles(diff_for("svc/api.py", line), load_policy(policy_file))


def test_the_model_is_shown_only_the_skills_that_apply_to_the_changed_files():
    billing = build_user_prompt(parse_diff(SAMPLE), POLICY, [], 8)
    assert "[money-handling v1]" in billing and "order of tax and" in billing
    assert "schema-migrations" not in billing

    other = build_user_prompt(parse_diff(diff_for("svc/api.py", ["x = 1"])), POLICY, [], 8)
    assert "Team guidance" not in other


def test_guidance_left_in_the_policy_file_is_refused_with_directions(tmp_path):
    policy_file = tmp_path / "policy.toml"
    policy_file.write_text('[[paths]]\nglob = "billing/*"\ninstructions = "check rounding"\n')
    with pytest.raises(PolicyError, match="skills/ folder"):
        load_policy(policy_file)


def test_a_knowledge_rule_cannot_reuse_a_built_in_rule_id(copy):
    rule = copy / "rules/http-call-without-timeout.toml"
    edit(rule, 'id = "http-call-without-timeout"', 'id = "manual-csv"')
    rule.rename(copy / "rules/manual-csv.toml")
    policy_file = copy.parent / "policy.toml"
    policy_file.write_text('[knowledge]\ndir = "knowledge"\n')
    with pytest.raises(PolicyError, match="already used by a built-in rule"):
        load_policy(policy_file)
