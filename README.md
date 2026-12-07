# Week 18 Research Memo Generator — multi-agent implementation

A LangGraph supervisor team that turns the fictional 12-paragraph corpus into a cited,
250–350-word research memo, with real MCP retrieval, persistent resumable state,
rolling-summary memory, traces, and an honest comparison against the single-agent
baseline. No real market data; no secrets in code or logs.

## Setup

Python 3.11+ (developed on 3.14). From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt  # mcp, langgraph
python check_server.py           # real stdio MCP check, no API key needed
```

### Model configuration (`.env`, gitignored)

The file has two sections; `MODEL_NAME` appears in both, so tooling parses it by
section (`llm_client.load_settings`):

```text
# Main LLM
MODEL_API_KEY=...        # LongCat-2.5 endpoint credentials
MODEL_BASE_URL=...
MODEL_NAME=LongCat-2.5   # exact model id advertised by GET {base}/models

# System One Model
LAYA_API_KEY=...
LAYA_BASE_URL=http://localhost:11435/v1/systemone
MODEL_NAME=laya          # reviewer model (System One / Laya)
```

Export the sections into your shell before running the evaluator (Windows PowerShell;
POSIX: `set -a; . ./.env; set +a` loses the duplicate-name distinction, so prefer the
section-aware snippet below / the lab's own environment):

```powershell
$section='Main LLM'; Get-Content .env | ForEach-Object {
  $line=$_.Trim(); if($line -eq ''){return}
  if($line.StartsWith('#')){ $script:section=$line.TrimStart('#').Trim(); return }
  if($line -match '^([A-Za-z_][A-Za-z0-9_]*)=(.*)$'){
    $k=$matches[1]; $v=$matches[2]
    if($k -eq 'MODEL_NAME' -and $script:section -ne 'Main LLM'){return}
    Set-Item -Path "env:$k" -Value $v } }
```

Presence check (never prints values):
`python -c "import os; print({n: bool(os.getenv(n)) for n in ('MODEL_API_KEY','MODEL_BASE_URL','MODEL_NAME','LAYA_BASE_URL')})"`

If a configured `MODEL_NAME` is rejected by the provider, the code checks the advertised
catalog and resolves a trailing `*` wildcard (e.g. `LongCat-2.5*` → `LongCat-2.5`);
anything else raises a clear configuration error listing valid ids.

## Run

```bash
python run_eval.py --output results/evaluation.json      # recommended: auto-loads .env first
python evaluate.py --output results/evaluation.json      # baseline + team, all five topics
python -c "import json,team; print(json.dumps(team.run_topic('Assess Solara home battery sales and pricing trends.','T02'), indent=2))"
```

`run_eval.py` applies the sectioned `.env` to the process environment before invoking
the harness (explicitly exported values win), so you need not export credentials by
hand; use it when the shell does not already provide `MODEL_API_KEY`/`MODEL_BASE_URL`/
`MODEL_NAME`.

Default-off stretch flags: `TEAM_REVIEW_MODE=vote`, `TEAM_PLANNER=1`,
`EXTRA_CORPUS_DIR=<folder>`. See `STRETCH.md`.

## Architecture

```
START -> entry -> [planner*] -> supervisor -> researcher -> supervisor -> writer
                                     -> supervisor -> reviewer -> accept | revise -> writer ...
                              supervisor -> END (completed | escalated_*)
```

* **Supervisor** — the only router. Each turn it asks the Main LLM with exactly three
  typed handoff tools, then validates the proposal against a deterministic policy that
  enforces the 8-turn cap and 3-rejection cap. Policy always wins on disagreement;
  malformed output falls back to the policy. Scratchpad is written atomically after
  every supervisor turn.
* **Researcher** — the only node using MCP. A genuine stdio client opens
  `mcp_server.py`, validates `search_corpus` and its input schema, runs 2–3 focused
  queries, deduplicates/validates `P\d{2}` sources, ranks by topic overlap, splits dense
  paragraphs, and returns 3–5 snippets. It never reads corpus files or calls the LLM.
* **Writer** — shared state only. Produces JSON `{title, body, footnotes}`, body target
  ~250–285 words so the rendered memo stays in 250–350; one JSON repair attempt; usage
  recorded per call.
* **Reviewer** — memo + static rubric only. Deterministic hard checks (length body and
  rendered, citation presence/validity/footnote coverage, numeric-claim citations, tone,
  limitations) plus a System One **Laya** typed-decision pass over chunked excerpts.
  Hard failures always force `revise`; Laya unreachable falls back to deterministic
  checks with an explicit reason. It never sees snippets/topic/corpus.
* **Memory** — `messages` log with estimated tokens; when estimates exceed 8,000 the
  supervisor replaces old messages with one deterministic structured summary plus a
  small recent window (`last_compacted_message_count` makes it idempotent).
* **Resume** — `scratchpad/run-<id>.json` stores `pending_role`; `entry` re-enters the
  pending worker directly. Terminal runs are never silently restarted; invalid schemas
  are rejected with a log line.
* **Traces** — `traces/run-<id>.jsonl`, one JSON event per line (handoffs, MCP calls,
  verdicts, compaction, scratchpad writes, sanitized errors).

`total_tokens` sums provider-reported totals for chat calls and System One input+output;
if any call lacks usage it becomes `null` rather than a partial sum.

## Evaluation

`results/evaluation.json` is the untouched harness output; `results/manual_review.md`
records the manual rubric decisions; `results/comparison.md` has the failure-rate /
error-amplification discussion. Per-topic evidence: `traces/run-T0*.jsonl`,
`scratchpad/run-T0*.json`.

| topic | team status | turns | rejections | mcp_calls | tokens | baseline status |
|---|---|---|---|---|---|---|
| T01 | completed | 4 | 0 | 3 | 10,174 | completed (auto pass) |
| T02 | completed | 6 | 1 | 3 | 23,977 | completed (auto pass) |
| T03 | completed | 4 | 0 | 3 | 10,919 | **error (`TimeoutError`)** |
| T04 | completed | 6 | 1 | 3 | 16,616 | completed, length fail (389 words) |
| T05 | completed | 4 | 0 | 3 | 10,762 | completed (auto pass) |

Execution failures: baseline 1/5 (T03 timed out), team 0/5 → error amplification
**0.0** (≤ 1.0 target met); both counts are reported in `results/comparison.md`.
Automatic-check failures among completed memos: baseline 1/4 (T04 length), team 0/5;
counting the execution error as a failure gives baseline 2/5 vs team 0/5. Token totals:
baseline ≈17.7k across its 4 completed topics (T03 usage unknown) vs team ≈72.4k across
5 (team makes several calls per topic; fairness caveat in `results/comparison.md`).
Stretch-mode costs are reported separately there.

Manual rubric review: pending / recorded in `results/manual_review.md` (reviewer: the
learner; `rubric_pass` is only set there, never in the harness file).

## Limitations

* The reviewer checks rubric surface (length, citation form/coverage, tone); it cannot
  verify factual support — that requires the manual review.
* In the latest 2026-12-07 run System One/Laya was reachable for all five topics and cast
  a recorded vote on every memo; an earlier same-day run had T01/T02 fall back to
  deterministic checks, which that run's traces/output still show.
* The latest baseline T03 run ended in `TimeoutError`, so baseline token totals cover only
  the four completed topics; `evaluate.py` records the error class but not the cause.
* Compaction triggers only above an estimated 8,000 message tokens; short seed runs
  may stay below it. `tests/test_memory.py::test_synthetic_over_8000_fires_once_and_logs_trace`
  proves the mechanism deterministically; seed-run truth is reported, not claimed.
* The baseline sees the whole corpus in one call while the team retrieves excerpts in
  several calls; token comparisons are indicative, not a controlled experiment.
* `EXTRA_CORPUS_DIR` is exposure-only (see `STRETCH.md`); graded runs keep it off.
