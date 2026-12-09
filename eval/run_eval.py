"""CLI entrypoint to run the full Pramaan evaluation harness."""

from __future__ import annotations

from datetime import datetime

from pramaan.config import IST
from pramaan.eval.harness import render_markdown_summary, run_full_evaluation

if __name__ == "__main__":
    report = run_full_evaluation(as_of=datetime(2026, 6, 30, 23, 59, 59, tzinfo=IST))
    print(render_markdown_summary(report))
