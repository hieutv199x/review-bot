"""review_bot.py

Reviews a diff and prints findings for a human reviewer.

    python review_bot.py sample_diff.txt

This file is kept as the entry point so the command people already use keeps
working. The implementation lives in agents/pr_review; see README.md.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from agents.pr_review.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
