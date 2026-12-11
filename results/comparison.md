# Baseline vs team — evaluation comparison

Source: `results/evaluation.json`, produced **2026-12-12** with
`python run_eval.py --output results/evaluation.json`. Both systems used the same
Main LLM endpoint/model (`LongCat-2.5`), temperature 0, the fictional corpus
(`data/corpus.csv`, sources P01–P12) and the five fixed topics in `topics.json`.
The team also used the local System One model `laya` for reviewer votes; it was reachable
for all five topics in this run. The baseline sees the whole corpus in one call; the team
retrieves excerpts through MCP and pays for routing, verification and revision rounds.
This is a comparison of the chosen architectures, not a controlled experiment.

## Per-topic results

| topic | baseline status | baseline words | baseline auto | baseline tokens | team status | team turns | team rejections | team mcp_calls | team compaction | team tokens | team words | team auto | manual rubric (baseline / team) |
|---|---|---:|---|---:|---|---:|---:|---:|---:|---:|---:|---|---|
| T01 | completed | 348 | pass | 5,693 | completed | 4 | 0 | 3 | 1 | 12,583 | 340 | pass | pass / pass |
| T02 | completed | 323 | pass | 2,465 | completed | 4 | 0 | 3 | 1 | 7,383 | 296 | pass | pass / pass |
| T03 | completed | **378** | **fail (length)** | 5,476 | completed | 4 | 0 | 3 | 1 | 10,265 | 346 | pass | **fail** / pass |
| T04 | completed | 341 | pass | 4,731 | completed | 4 | 0 | 3 | 1 | 7,640 | 331 | pass | pass / pass |
| T05 | completed | 313 | pass | 2,887 | completed | 4 | 0 | 3 | 1 | 10,187 | 330 | pass | pass / pass |

Word counts are the evaluator's rendered count (title + body + footnotes). Auto checks are
the harness checks: rendered length 250–350, at least one `[Pxx]` citation, and no invalid
source IDs. The manual column is from `results/manual_review.md`; body length, claim-level
citation coverage, tone and limitations are judged there because the harness leaves
`rubric_pass=null`.

## Failure rates and error amplification

The assignment defines error amplification as the multi-agent **rubric-failure rate**
divided by the single-agent rubric-failure rate. Three definitions are reported so the
counts are never hidden:

| Definition | Baseline | Team | Ratio |
|---|---:|---:|---:|
| **Manual rubric failures** | **1/5 (0.20)** | **0/5 (0.0)** | **0.0** |
| Automatic-check failures | 1/5 (0.20) | 0/5 (0.0) | 0.0 |
| Execution failures (error/escalation) | 0/5 | 0/5 | **undefined (0/0)** |

- The baseline's one rubric failure is **T03**: the memo is 378 rendered words, above the
  350-word limit (body 337 passes). Its citations, footnotes, tone and limitations pass.
- The team's five memos all pass the manual five-rule review. The team recorded zero
  reviewer rejections in this run (all five first drafts were accepted by Laya and the
  deterministic checks).
- **Execution failures are 0/5 for both systems**, so the execution-based ratio is
  undefined, not 0. It is reported as 0/0 rather than dividing by zero. The rubric-based
  ratio is 0.0 because the baseline has one failure and the team has none.
- An execution error or `escalated_*` status is always treated as a rubric failure, never
  as a successful completion. No team escalation occurred; no cap was hit.

## Tokens and cost

| system | tokens (provider-reported) | scope |
|---|---:|---|
| baseline | 21,252 | all five completed topics |
| team | 48,058 | all five completed topics |

The team total is about **2.3×** the baseline total (48,058 / 21,252). The team makes
several calls per topic (supervisor routing, writer, reviewer) and pays for the scratchpad
summary/reviewer context; the baseline makes one call over the whole corpus. Cost per
token is not exposed by the endpoint, so **cost is not measured**; only token counts are
reported. The comparison is indicative, not a controlled experiment.

## Reliability notes for this run

- **Reviewer model:** System One/Laya was reachable for all five topics. Each team entry
  has one recorded Laya vote with `accept` and no error; see `results/evaluation.json`
  votes and `traces/run-T0*.jsonl` `reviewer/verdict`.
- **MCP:** every team topic recorded exactly 3 successful `search_corpus` calls (15 total);
  traces show `researcher/mcp_query` events with queries and returned source IDs.
- **Compaction:** all five team runs fired `memory_compaction` once. Before totals ranged
  8,232–11,022 estimated/provider-based tokens; after totals 430–906; each left one
  structured summary message. See the trace event and `compaction_count=1` in every
  scratchpad.
- **Resume:** the latest evaluation runs all started fresh (`resumed=false`). The real
  kill-and-restart evidence is preserved from the earlier T02 run:
  `scratchpad/run-T02.before-resume.json` (`pending_role=reviewer`, `mcp_calls=3`) and
  `traces/run-T02.jsonl` `run/resume` + `entry/resume_worker`; research was not repeated.
  The deterministic resume path is also covered by `tests/test_adapter.py`.
- **Manual rubric review:** assistant-led, learner-assisted, dated 2026-12-12. The learner
  must confirm or override the decisions; `rubric_pass` remains `null` in the untouched
  harness file and is set only in `results/evaluation_reviewed.json`.

## Stretch modes

Stretch results are stored separately and never overwrite `results/evaluation.json`. The
saved vote/planner files were produced on 2026-12-01 (before the compaction instrumentation),
so their token totals are indicative rather than directly comparable to the 2026-12-12 core
run. The vote file's T01 entry also carried a 4-item planner plan; the other four vote
entries are pure vote mode. Treat this as exposure evidence, not a controlled cost study.

| mode | runs | total tokens | notes |
|---|---:|---:|---|
| single reviewer (core, 2026-12-12) | 5 | 48,058 | all completed; one Laya vote each; all memos accepted |
| democratic vote (2026-12-01) | 5 | 74,657 | two independent Laya passes; conservative split rule; T04 needed 2 rounds / 4 votes; T01 has a planner caveat |
| planner above supervisor (2026-12-01) | 5 | 48,458 | 2–4 sub-questions per topic; supervisor still routes; tokens are close to core in this run |
| Kanban queue | tests | — | `tests/test_kanban.py`: concurrent claims, owner-only completion, stale-lock recovery; no duplicate work |
| extra local corpus | test | — | `tests/test_mcp_extra.py`: real stdio server lists/reads `corpus://extra/<stem>` and returns a matching `EXnn` snippet |

Vote mode's extra reviewer tokens are about **+26.6k** over the single-reviewer core
(74,657 vs 48,058, roughly +55%), with no measurable quality gain in this sample (all core
memos already passed). The vote mode's T04 did record one rejection round; the core run
accepted T04 on the first draft. The difference may be run-to-run model variance, not a
controlled treatment effect. Planner mode added a decomposition call but its saved total
(48,458) is almost the same as the core total (48,058); the runs are from different dates,
so this is not a clean cost estimate.

## Honest caveats

- The baseline has full-corpus access while the team retrieves excerpts; the comparison
  measures the architectures, not a controlled experiment.
- The harness records only the error class for a failed provider call; none occurred in
  this run. Earlier runs preserve a baseline `TimeoutError` in
  `results/archive/evaluation-2026-12-07.json`; the current result is the 2026-12-12 run.
- The manual review is an assistant draft; human confirmation is required before
  submission. `rubric_pass` in `results/evaluation.json` is still `null`.
- The reviewer checks rubric surface (length, citation form/coverage, tone, limitations)
  and cannot verify factual support; the manual review adds claim-level reading.
