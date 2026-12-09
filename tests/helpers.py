from pathlib import Path

from agents.pr_review.policy import load_policy

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = (ROOT / "sample_diff.txt").read_text(encoding="utf-8")
POLICY = load_policy(ROOT / "review_policy.toml")


def diff_for(path: str, added: list[str], start: int = 1) -> str:
    body = "\n".join("+" + line for line in added)
    return (
        f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n"
        f"@@ -{start},0 +{start},{len(added)} @@\n{body}\n"
    )
