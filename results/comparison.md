# Baseline vs team — evaluation comparison

Source: `results/evaluation.json` (harness output, untouched), produced 2026-12-07 with
`python run_eval.py --output results/evaluation.json`. Both systems used the same
Main LLM endpoint/model (`LongCat-2.5`), temperature 0, the fictional corpus
(`data/corpus.csv`, sources P01–P12) and the five seed topics in `topics.json`.
The team also used the System One model `laya` for reviewer votes; it was reachable
for all five topics in this run.

## Per-topic results

| topic | baseline status | baseline words | baseline auto checks | team status | team turns | team rejections | team mcp_calls | team tokens | team words | team auto checks |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|---|
| T01 | completed | 285 | pass | completed | 4 | 0 | 3 | 10,174 | 292 | pass |
| T02 | completed | 321 | pass | completed | 6 | 1 | 3 | 23,977 | 333 | pass |
| T03 | **error (`TimeoutError`)** | — | — | completed | 4 | 0 | 3 | 10,919 | 327 | pass |
| T04 | completed | **389** | **fail (length)** | completed | 6 | 1 | 3 | 16,616 | 311 | pass |
| T05 | completed | 294 | pass | completed | 4 | 0 | 3 | 10,762 | 335 | pass |

Word counts are the evaluator's rendered count (title + body + footnotes); the assignment's
body rule is applied by the writer/reviewer prompts. Auto checks = length 250–350, at least
one `[Pxx]` citation, no invalid source IDs.

## Failure rates and error amplification

- **Execution failures:** baseline **1/5** (T03 timed out before returning a memo),
  team **0/5**. Error amplification = team rate / baseline rate = **0.0**, which meets
  the ≤ 1.0 target under this definition.
- **Automatic-check failures among completed memos:** baseline 1/4 (T04 length), team 0/5.
  Counting the T03 execution error as a failure too, baseline is 2/5 vs team 0/5 — the
  ratio remains 0.0.
- An execution error or `escalated_*` status is treated as a failure, never as a rubric
  pass. No team escalation occurred; no cap was hit (T02 and T04 each finished on turn 6
  with one rejection).

Caveat on the single baseline error: `evaluate.py` deliberately records only the error
class, so the exact provider/network cause behind `TimeoutError` is not captured. The run
is reported honestly rather than retried inside the harness.

Follow-up diagnosis (2026-12-07, outside the harness): an isolated call to
`baseline.run_topic('Assess SwiftCart delivery growth, reliability and costs.', 'T03')`
completed successfully in **43.7 s** (`status=completed`, 271 words, 3,637 tokens). This
indicates the recorded `TimeoutError` was transient provider latency rather than a
deterministic failure of that topic; it also shows the call can take a large fraction of
baseline's 120 s timeout, which matters because `baseline.py` has no retry/backoff. The
harness output in `results/evaluation.json` is left unchanged.

## Tokens and cost

| system | tokens (provider-reported) |
|---|---:|
| baseline | 17,732 across the 4 completed topics (T03 usage unknown: `null`) |
| team | 72,448 across all 5 topics |

Cost per token is not exposed by the endpoint, so **cost is not measured**; only token
counts are reported. The baseline total is necessarily partial because T03 returned no
usage, so the comparison understates baseline spend slightly. The team total is roughly
4.1× the completed-baseline total because it makes several calls per topic (supervisor
routing, writer, reviewer votes) while the baseline makes one call over the whole corpus.
This is a fairness limitation, not a controlled experiment: the baseline sees all 12
paragraphs at once, the team retrieves excerpts via MCP and pays for coordination and
verification rounds.

## Reliability notes for this run

- **Reviewer model:** System One/Laya was reachable for all five topics; every team entry
  has recorded `laya` votes (decisions, confidences, chunk counts) in `evaluation.json`
  and `traces/run-T0*.jsonl`. T02 and T04 each show two votes because the first verdict
  was `revise` (accepted after one revision).
- **MCP:** every team topic recorded exactly 3 successful `search_corpus` calls
  (15 total); traces show connect/query/result events.
- **Compaction:** `compaction_count=0` on all five seed runs — the estimated message-token
  budget stayed below the 8,000 threshold. The mechanism is proven by the synthetic test
  `tests/test_memory.py::test_synthetic_over_8000_fires_once_and_logs_trace`; no seed-run
  compaction event is claimed.
- **Resume:** all five team runs started fresh (`resumed=false`). The kill-and-resume
  demonstration and its evidence remain in the earlier scratchpad/trace artifacts; the
  required resume behavior is also covered by `tests/test_adapter.py`.
- **Manual rubric review:** still pending. `results/manual_review.md` is an assistant draft
  against the previous (2026-12-01) memos and must be redone against the copies in
  `results/memos/` before submission; `rubric_pass` remains `null` in the harness file.

## Stretch modes

Vote mode and planner mode results are stored separately (`results/vote_runs.json`,
`results/planner_runs.json`) and never overwrite `results/evaluation.json`; see
`STRETCH.md`. They are excluded from the core comparison above.