import pytest

from agents.pr_review.diff_parser import DiffError, parse_diff

from .helpers import SAMPLE, diff_for


def test_sample_line_numbers_follow_the_new_file():
    file = parse_diff(SAMPLE).file("billing/invoice.py")
    assert file.new_line(14).text.strip().startswith("return subtotal * (1 + self.tax_rate)")
    assert file.new_line(35).text.strip() == "except Exception:"
    assert file.new_line(40).text.strip().startswith("f.write(")
    assert [ln.new_no for ln in file.added()] == [14, 32, 33, 34, 35, 36, 38, 39, 40, 41]


def test_wrong_hunk_counts_are_reported_not_fatal():
    warnings = parse_diff(SAMPLE).warnings
    assert len(warnings) == 2
    assert "declares 7 old / 7 new" in warnings[0]


def test_correct_hunk_counts_produce_no_warning():
    assert parse_diff(diff_for("a.py", ["x = 1", "y = 2"])).warnings == []


def test_removed_lines_have_no_new_number():
    diff = "--- a/a.py\n+++ b/a.py\n@@ -1,2 +1,2 @@\n-old\n+new\n same\n"
    file = parse_diff(diff).file("a.py")
    assert [(ln.kind, ln.new_no) for ln in file.lines] == [("-", None), ("+", 1), (" ", 2)]


def test_multiple_files_and_new_file():
    diff = diff_for("a.py", ["x = 1"]) + "diff --git a/b.py b/b.py\n--- /dev/null\n+++ b/b.py\n@@ -0,0 +1,1 @@\n+y = 2\n"
    assert [f.path for f in parse_diff(diff).files] == ["a.py", "b.py"]


@pytest.mark.parametrize("text", ["", "hello, this is not a diff", "diff --git a/x b/x\nindex 1..2\n"])
def test_input_without_changes_is_rejected(text):
    with pytest.raises(DiffError):
        parse_diff(text)
