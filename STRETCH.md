# Stretch goals — Week 18.2 multi-agent memo team

All stretch work is additive and default-off. The graded core (single supervisor,
MCP researcher, writer, deterministic + System One reviewer) is unchanged when every
flag below is unset. Flags are read from the environment; no flag changes the corpus,
rubric, caps, or the evaluator.

## Stretch A (requested): System One model "Laya" powers the reviewer

The **reviewer** agent calls the System One endpoint defined in the `System One Model`
section of `.env` (`LAYA_API_KEY`, `LAYA_BASE_URL`, `LAYA_MODEL_NAME`/`MODEL_NAME`).
Laya is a typed-decision model: it accepts `{state, questions}` where each question has
`instructions`, `type` (`choice`) and `criteria`, and returns one typed answer per
question. The reviewer asks three independent questions per memo chunk:

* `verdict` — accept / revise against the rubric;
* `citation_coverage` — complete / incomplete;
* `tone_structure` — acceptable / needs_work.

Laya's state context is capped (about 495 tokens depending on the question text), so
the rendered memo is split into sentence-aligned chunks of at most 1,200 characters and
each chunk is reviewed independently; the pass decision is `revise` if any chunk's
verdict is `revise`. Hard deterministic checks (word counts, citation/footnote coverage,
numeric-claim citations, tone keywords, limitations) remain authoritative: a hard
failure always yields `revise` even if Laya says accept, and if Laya is unreachable the
reviewer falls back to deterministic checks with an explicit reason instead of failing
the run. The memo and rubric are Laya's only inputs — it never sees snippets, topic,
summary, or corpus.

Evidence: `traces/run-T*.jsonl` events `reviewer/verdict` carry the vote decisions,
confidences, chunk counts and any error; `results/*_runs.json` record per-run votes.

## Stretch 10.1: Democratic two-reviewer vote (+5)

Flag: `TEAM_REVIEW_MODE=single|vote` (default `single`).

In `vote` mode two independent Laya passes review the same memo. They use different
instruction phrasings, separate question batches, and never see each other's answers.
Aggregation rule: both `accept` → accept; anything else → `revise` (conservative split
rule). One rejection is counted per review *round*, not per vote, and the same 8-turn /
3-rejection caps apply. Each vote records decision, confidence, reasons, chunks and
token usage. Cost comparison (extra reviewer tokens/latency vs single mode) is reported
in `results/comparison.md`.

## Stretch 10.2: Planner above the supervisor

Flag: `TEAM_PLANNER=1` (default off).

An entry routing step sends a fresh run to a `planner` node before the first supervisor
turn. The planner (Main LLM) decomposes the topic into 2–4 sub-questions, stored as a
typed `plan` list in state and traced (`entry/plan_first`, `planner/plan`). The
researcher then uses those sub-questions as its focused MCP queries. The supervisor
still performs every handoff and remains the only router; the planner cannot dispatch
workers and is skipped entirely when the flag is off. Extra token cost and any quality
difference vs the core run are reported in `results/comparison.md`.

## Stretch 10.3: Hermes-style Kanban task queue

Module: `kanban.py` (default-off, not used by the graded path). Tasks persist as
`queue/task-<id>.json`; claiming uses an exclusive `O_CREAT|O_EXCL` lock file plus an
atomic `os.replace` status update, so multiple replicas never double-claim. Crashed
claims are reclaimable after a TTL (`stale_seconds`, default 600s).
Tests: `tests/test_kanban.py` covers concurrent claimers (no duplicate claims), owner-
only completion, stale-lock recovery after a crash/restart, and release back to the pool.

## Stretch 10.4: Real local data source through MCP (exposure only)

Env: `EXTRA_CORPUS_DIR=<folder>` (default unset). When set, `mcp_server.py` additionally
exposes every `*.md`/`*.txt` file as `corpus://extra/<stem>` and appends genuinely
matching paragraphs (source IDs `EXnn`) to `search_corpus` results only while spare
capacity remains. The graded fictional corpus, resource URIs, tool signature and return
shape are unchanged. Integration test: `tests/test_mcp_extra.py` starts a real stdio
server against a temporary notes folder and asserts the extra resource and search hit.

**Limitation:** the static rubric validates source IDs `P01`–`P12`, so team runs keep
this feature disabled; wiring `EXnn` citations into graded memos would require a rubric
change, which is out of scope. The feature is therefore exposure/provenance evidence,
not part of the graded comparison.

## Fairness note

Every mode uses the same Main LLM endpoint/model and temperature 0, the same corpus and
seed topics. Stretch runs are reported separately and never overwrite
`results/evaluation.json`.
