"""Write readable memo copies from results/evaluation.json.

The harness keeps the memo text in JSON; this helper writes one Markdown file per
topic/system so the manual rubric review and the Word report can cite them.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EVALUATION = ROOT / "results" / "evaluation.json"
MEMOS = ROOT / "results" / "memos"


def main() -> None:
    data = json.loads(EVALUATION.read_text(encoding="utf-8"))
    MEMOS.mkdir(parents=True, exist_ok=True)
    for system, key in (("baseline", "baseline"), ("team", "multi_agent")):
        for run in data.get(key, []):
            topic_id = run.get("topic_id", "unknown")
            memo = run.get("memo")
            if not isinstance(memo, str) or not memo.strip():
                memo = (
                    "No memo produced\n\n"
                    f"{topic_id} {system} run ended with status {run.get('status')!r}"
                    f" ({run.get('error_type') or run.get('status_reason') or 'no detail'})."
                )
            (MEMOS / f"{system}-{topic_id}.md").write_text(memo.rstrip() + "\n", encoding="utf-8")
    print(f"Wrote memo copies to {MEMOS}")


if __name__ == "__main__":
    main()
