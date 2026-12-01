# Demo checklist (≈3 minutes)

Everything below is reproducible from a clean checkout with the README commands.

1. **MCP works over stdio (no key):** `python check_server.py` → lists both resources,
   reads them, calls `search_corpus`.
2. **One complete run:** `python -c "import team; r=team.run_topic('Assess rooftop solar installation trends in Northstar.','T01'); print(r['status'], r['turns'])"`
   → `completed`, and `traces/run-T01.jsonl` shows
   `supervisor → researcher → supervisor → writer → supervisor → reviewer → accept`.
3. **MCP evidence:** in that trace, `researcher/mcp_query` events show the queries,
   limits and returned `Pxx` sources.
4. **Scratchpad + resume:** start a topic, kill it while `pending_role` is set
   (`scratchpad/run-<id>.json`), rerun → trace gains `run/resume` and
   `entry/resume_worker`; work is not duplicated.
5. **Compaction:** `python -m unittest tests.test_memory.TestCompaction.test_synthetic_over_8000_fires_once_and_logs_trace -v`
   shows the 8,000-token trigger, before/after counts and idempotence. Seed runs report
   honestly whether they crossed the threshold.
6. **Evaluation:** `results/evaluation.json` (baseline vs team) and
   `results/comparison.md`; manual decisions in `results/manual_review.md`.
7. **Stretch (optional):** `TEAM_REVIEW_MODE=vote` / `TEAM_PLANNER=1` runs and
   `tests/test_kanban.py`, `tests/test_mcp_extra.py`; see `STRETCH.md`.

Evidence paths: `traces/run-T01..T05.jsonl`, `scratchpad/run-T01..T05.json`,
`results/evaluation.json`, `results/vote_runs.json`, `results/planner_runs.json`.
