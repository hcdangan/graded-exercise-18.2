# Demo checklist (≈3 minutes)

Everything below is reproducible from a clean checkout with the README commands.

1. **MCP works over stdio (no key):** `python check_server.py` → lists both resources,
   reads them, calls `search_corpus`, and prints the returned snippets.

2. **One complete run:** `python -c "import team; r=team.run_topic('Assess rooftop solar installation trends in Northstar.','T01'); print(r['status'], r['turns'])"`
   → `completed 4`, and `traces/run-T01.jsonl` shows
   `supervisor → researcher → supervisor → writer → supervisor → reviewer → accept`.
   The same command returns `trace_pattern_ok=True`.

3. **MCP evidence:** in that trace, `researcher/mcp_query` events show the queries,
   limits and returned `Pxx` sources. `results/evaluation.json` records `mcp_calls=3`
   for every team topic.

4. **Scratchpad + resume:** `scratchpad/run-T02.before-resume.json` is the pre-kill
   snapshot (`status=in_progress`, `pending_role=reviewer`, `mcp_calls=3`). The T02 trace
   contains `run/resume` and `entry/resume_worker`; research was not repeated. Unit
   coverage: `python -m unittest tests.test_adapter.TestResume -v`.

5. **Compaction (real run):** every 2026-12-12 core run fired `memory_compaction` once
   (see `traces/run-T01..T05.jsonl` and `compaction_count=1` in each scratchpad).
   `traces/run-T04-smoke.jsonl` additionally contains two events with before/after
   totals, threshold 8,000 and the structured summary; `scratchpad/run-T04-smoke.json`
   keeps one summary message, not a duplicate. The deterministic trigger/idempotence
   test is: `python -m unittest tests.test_memory.TestCompaction -v`.

6. **Evaluation:** `results/evaluation.json` (untouched harness output) and
   `results/comparison.md`; manual decisions in `results/evaluation_reviewed.json` and
   `results/manual_review.md`.

7. **Stretch (optional):** `results/vote_runs.json` (two Laya passes, conservative
   aggregation), `results/planner_runs.json` (planner above the supervisor),
   `python -m unittest tests.test_kanban -v`, and
   `python -m unittest tests.test_mcp_extra -v` (real stdio extra-corpus resource).

8. **Evidence report:** `Week18_HarleyDangan_MultiAgent_Project_Report.docx` (the
   architecture diagram is embedded in the report).

9. **One-command validation:** `python validate_setup.py` checks configuration, MCP,
   Laya, traces, scratchpads, compaction, evaluation, stretch files and the report
   (`--setup-only` skips saved-evidence checks on a fresh checkout).

Evidence paths: `traces/run-T01..T05.jsonl`, `scratchpad/run-T01..T05.json`,
`results/evaluation.json`, `results/evaluation_reviewed.json`, `results/vote_runs.json`,
`results/planner_runs.json`, and the Word report.
