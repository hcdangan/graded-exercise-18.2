# Baseline vs team — evaluation comparison

Source: `results/evaluation.json` (harness output, untouched), produced 2026-12-07 with
`python run_eval.py --output results/evaluation.json`. Both systems used the same
Main LLM endpoint/model (`LongCat-2.5`), temperature 0, the fictional corpus
(`data/corpus.csv`, sources P01–P12) and the five seed topics in `topics.json`.
The team additionally used the System One model `laya` for reviewer votes where available.

## Per-topic results

| topic | baseline status | baseline words | baseline auto checks | team status | team turns | team rejections | team mcp_calls | team tokens | team words | team auto checks |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|---|
| T01 | completed | 325 | pass | completed | 4 | 0 | 3 | 7,765 | 315 | pass |
| T02 | completed | 321 | pass | completed | 4 | 0 | 3 | 9,311 | 344 | pass |
| T03 | completed | **378** | **fail (length)** | completed | 4 | 0 | 3 | 12,486 | 312 | pass |
| T04 | completed | 322 | pass | completed | **8** | **2** | 3 | 31,484 | 348 | pass |
| T05 | completed | 312 | pass | completed | 4 | 0 | 3 | 8,724 | 332 | pass |

Word counts are the evaluator's rendered count (title + body + footnotes); the assignment's
body rule is applied by the writer/reviewer prompts. Auto checks = length 250–350, at least
one `[Pxx]` citation, no invalid source IDs.

## Failure rates and error amplification

- **Execution failures:** baseline 0/5, team 0/5. Error amplification is therefore
  **undefined (0/0)**. Both counts are reported instead of dividing by zero.
- **Automatic-check failures:** baseline 1/5 (T03 length), team 0/5. Under this stricter
  definition the ratio is 0.0 (team failures / baseline failures).
- **Escalations/caps:** none. T04 reached the 8-supervisor-turn cap boundary and recorded
  2 reviewer rejections before accepting on the third verdict; it was not escalated.

An execution error or an `escalated_*` status is treated as a failure, never as a rubric
pass. No such runs occurred here.

## Tokens and cost

| system | tokens (sum of provider-reported totals) |
|---|---:|
| baseline | 16,799 |
| team | 69,770 |

Cost per token is not exposed by the endpoint, so **cost is not measured**; only token
counts are reported. The team total is roughly 4.2× the baseline because it makes several
calls per topic (supervisor routing, writer, reviewer votes) while the baseline makes one
call over the whole corpus. This is a fairness limitation, not a controlled experiment:
the baseline sees all 12 paragraphs at once, the team retrieves excerpts via MCP and pays
for coordination and verification rounds.

## Reliability notes for this run

- **Reviewer model:** System One/Laya was unreachable for T01 and T02 (`ProviderError` in
  the trace and `votes[].error` in `evaluation.json`); those two memos were accepted on
  deterministic rubric checks only, exactly as designed. T03–T05 have recorded Laya votes.
  Claims about Laya's added value therefore rest on three topics, not five.
- **MCP:** every team topic recorded exactly 3 successful `search_corpus` calls
  (15 total); traces show connect/query/result events.
- **Compaction:** `compaction_count=0` on all five seed runs — the estimated message-token
  budget stayed below the 8,000 threshold. The mechanism is proven by the synthetic test
  `tests/test_memory.py::test_synthetic_over_8000_fires_once_and_logs_trace`; no seed-run
  compaction event is claimed.
- **Resume:** all five runs started fresh (`resumed=false`). The kill-and-resume
  demonstration and its evidence remain in the earlier scratchpad/trace artifacts; the
  required resume behavior is also covered by `tests/test_adapter.py`.
- **Manual rubric review:** still pending. `results/manual_review.md` is an assistant draft
  against the previous (2026-12-01) memos and must be redone against the copies in
  `results/memos/` before submission; `rubric_pass` remains `null` in the harness file.

## Stretch modes

Vote mode and planner mode results are stored separately (`results/vote_runs.json`,
`results/planner_runs.json`) and never overwrite `results/evaluation.json`; see
`STRETCH.md`. They are excluded from the core comparison above.