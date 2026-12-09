import json
import subprocess
import sys

from agentkit import human_gate
from agentkit.gateway import MockClient
from agentkit.trace import Tracer
from agents.pr_review import cli
from agents.pr_review.pipeline import run_review
from agents.pr_review.render import to_markdown

from .helpers import POLICY, ROOT, SAMPLE

SAMPLE_PATH = str(ROOT / "sample_diff.txt")


def answers(*items):
    queue = list(items)

    def ask(_prompt):
        if not queue:
            raise EOFError
        return queue.pop(0)

    return ask


def result():
    return run_review(SAMPLE, policy=POLICY, client=MockClient(ROOT / "evals/recordings"), tracer=Tracer(None))


def test_accept_reject_edit_skip_are_recorded():
    review = result()
    decisions = human_gate.review(
        review.findings, ask=answers("a", "r", "not a real risk here", "e", "Reworded.", "s", "q"), show=lambda _: None
    )
    assert [d.action for d in decisions] == ["accepted", "rejected", "edited", "skipped"]
    assert [f.status for f in review.findings[:3]] == ["accepted", "rejected", "edited"]
    assert review.findings[2].rationale == "Reworded."
    assert decisions[1].note == "not a real risk here"


def test_rejected_findings_leave_the_rendered_review():
    review = result()
    rejected_title = review.findings[0].title
    human_gate.review(review.findings, ask=answers("r", "", "q"), show=lambda _: None)
    review.human_reviewed = True
    text = to_markdown(review)
    assert rejected_title not in text and "Rejected by the reviewer: 1." in text
    assert "Draft" not in text


def test_running_out_of_input_stops_cleanly():
    review = result()
    assert human_gate.review(review.findings, ask=answers("a"), show=lambda _: None)[0].action == "accepted"


def test_unreviewed_output_is_marked_as_a_draft():
    assert "Draft. No human has reviewed these findings yet." in to_markdown(result())


def test_cli_default_run(capsys):
    assert cli.main([SAMPLE_PATH, "--no-trace"]) == 0
    out = capsys.readouterr().out
    assert "Attention needed: HIGH" in out and "total_override" in out


def test_cli_json_and_fail_on(capsys):
    assert cli.main([SAMPLE_PATH, "--no-trace", "--format", "json", "--fail-on", "high"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["risk"]["level"] == "high" and len(payload["findings"]) == 8


def test_cli_reports_bad_input_without_a_traceback(tmp_path, capsys):
    garbage = tmp_path / "x.diff"
    garbage.write_text("not a diff")
    assert cli.main([str(garbage), "--no-trace"]) == 2
    assert cli.main([str(tmp_path / "missing.diff"), "--no-trace"]) == 2
    err = capsys.readouterr().err
    assert "does not look like a unified diff" in err and "cannot read diff" in err


def test_cli_writes_decisions_log(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", answers("a", "q"))
    assert cli.main([SAMPLE_PATH, "--interactive", "--runs-dir", str(tmp_path)]) == 0
    record = json.loads((tmp_path / "decisions.jsonl").read_text().splitlines()[0])
    assert record["action"] == "accepted" and record["finding_id"] == "F1"


def test_original_command_still_works():
    done = subprocess.run(
        [sys.executable, "review_bot.py", "sample_diff.txt", "--no-trace"], cwd=ROOT, capture_output=True, text=True
    )
    assert done.returncode == 0 and "## Automated review" in done.stdout
