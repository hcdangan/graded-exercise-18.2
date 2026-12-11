# Week 18.2 — Multi-Agent Research Memo Generator
# written by: Harley Dangan
# Submitted to the Asian Institute of Management

Repository: <https://github.com/hcdangan/graded-exercise-18.2>

A LangGraph supervisor team that turns the fictional 12-paragraph corpus into a cited,
250–350-word research memo. The researcher uses a real MCP stdio client, the team keeps
resumable scratchpad state, rolling-summary memory compacts above 8,000 tokens, every run
leaves a JSONL trace, and `results/` records an honest comparison with the unmodified
single-agent baseline. No real market data; no secrets in logs.

## 1. Prerequisites

- Python 3.12+ (developed and tested on Python 3.14; `pyproject.toml` requires 3.12).
- The course Main LLM endpoint (`MODEL_API_KEY`, `MODEL_BASE_URL`, `MODEL_NAME`).
- The lab-provided **Laya / System One** local server for the reviewer's qualitative pass.
  Without it, the reviewer still works using deterministic hard checks and records an
  explicit fallback reason; the saved evidence in this repository used Laya.
- Windows PowerShell or a POSIX shell.

## 2. Setup

### 2.1 Windows setup (PowerShell)

Open **Windows PowerShell** and change to the repository root:

```powershell
# Replace this with the actual path where you cloned the repository
cd "C:\path\to\graded-exercise-18.2"
```

1. Check which Python is available, then create and activate the virtual environment:

   ```powershell
   where.exe python
   python --version
   python -m venv .venv
   ```

   If PowerShell blocks activation with an execution-policy error, allow it for this
   terminal only, then activate:

   ```powershell
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   .\.venv\Scripts\Activate.ps1
   ```

   If `python` is not the version you want (or it opens the Microsoft Store), use the
   Windows launcher instead:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install the dependencies:

   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

3. Create the local `.env` file and open it in Notepad (or VS Code):

   ```powershell
   Copy-Item .env.example .env
   notepad .env
   ```

   Fill in the `Main LLM` section and leave the `System One Model` section as shown in
   Section 2.3. `.env` is git-ignored; never commit it or paste its values into a report.

4. Start Laya in a **second PowerShell window** using Section 2.4, then run the
   verification commands in Section 2.5. Keep the Laya window open while the reviewer is
   running.

### 2.2 macOS/Linux setup

From the repository root:

```bash
python3 --version
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
$EDITOR .env
```

Then follow Section 2.3 for the `.env` sections and Section 2.4 for the Laya server. On
macOS/Linux use the equivalent Laya release and the same `--server --host 127.0.0.1
--port 11435 --model <snapshot> --variant english` arguments.

### 2.3 Configure `.env`

Create a local `.env` from `.env.example` and fill in the Main LLM section. `.env` is
git-ignored and must never be committed or pasted into a report.

```text
# Main LLM
MODEL_API_KEY=<course key>
MODEL_BASE_URL=https://api.longcat.ai/openai
MODEL_NAME=LongCat-2.5

# System One Model
LAYA_API_KEY=laya
LAYA_BASE_URL=http://localhost:11435/v1/systemone
MODEL_NAME=laya
```

`MODEL_NAME` appears in both sections. `llm_client.load_settings` parses the file by
section: the `Main LLM` section drives the supervisor, writer and planner; the
`System One Model` section drives the reviewer. Explicit environment variables win over
file values. A trailing `*` in `MODEL_NAME` (for example `LongCat-2.5*`) is resolved
against the provider's advertised model list; an unknown name fails with a clear
configuration error.

### 2.4 Set up Laya locally (System One reviewer)

Laya is a typed-decision model: the reviewer sends `{state, questions}` and receives one
typed answer per question. This project uses **Laya.cpp** and the English
`convaiinnovations/laya` checkpoint, served at
`http://localhost:11435/v1/systemone`. The commands below are from scratch; `r0004` is
the release verified for this repository (check the
[releases page](https://github.com/lkarlslund/laya.cpp/releases) for a newer `rNNNN`).
They use `C:\Models` as an example runtime/model folder; substitute any folder you
control.

#### A. Download the Laya.cpp release (Windows)

The release binary is the recommended Windows path; you do not need to compile Laya.cpp.

```powershell
New-Item -ItemType Directory -Force C:\Models\laya | Out-Null
Set-Location C:\Models\laya
$release = "r0004"
$base = "https://github.com/lkarlslund/laya.cpp/releases/download/$release"
Invoke-WebRequest "$base/laya-$release-windows-amd64-cuda12.exe" `
  -OutFile "laya-$release-windows-amd64-cuda12.exe"
Invoke-WebRequest "$base/SHA256SUMS" -OutFile SHA256SUMS
Get-FileHash ".\laya-$release-windows-amd64-cuda12.exe" -Algorithm SHA256
Select-String -Path SHA256SUMS -Pattern "windows-amd64-cuda12.exe"
```

The two SHA-256 values must match. Use the CUDA 13 or Vulkan Windows asset instead if
your driver requires it (the release page also has `cuda13` and `vulkan` variants).

For **CUDA** execution, copy `cublas64_12.dll` and `cublasLt64_12.dll` beside the
executable (CUDA 12), or the matching CUDA 13 DLLs for the `cuda13` build. They are in
NVIDIA's cuBLAS redistribution archives, not the display driver. For the CPU fallback
used by this environment, use `--cpu` (shown below); it does not need those DLLs.

#### B. Download the English model from Hugging Face

The checkpoint is public and Apache 2.0. The official downloader pins the revision and
writes the layout expected by Laya.cpp. Install Git for Windows first if `git` is not
already on `PATH`:

```powershell
git clone https://github.com/lkarlslund/laya.cpp C:\Models\laya.cpp
Set-Location C:\Models\laya.cpp
python -m pip install huggingface_hub
python scripts\download_model.py --variant english
```

This creates `C:\Models\laya.cpp\models\laya`. `--variant all` downloads all three
checkpoints; the reviewer only needs `english`. If you prefer not to clone, the same
pinned files are in the [Hugging Face repository](https://huggingface.co/convaiinnovations/laya);
the official script is the least error-prone option because it preserves the expected
directory layout.

#### C. Start the Laya server

Keep this running in its own PowerShell window (from `C:\Models\laya`):

```powershell
Set-Location C:\Models\laya
.\laya-r0004-windows-amd64-cuda12.exe `
  --server --host 127.0.0.1 --port 11435 `
  --model "C:\Models\laya.cpp\models\laya" `
  --variant english --cpu
```

- `--cpu` is the verified fallback for machines whose GPU is older than the CUDA
  kernels' `sm_70` baseline or that do not have the cuBLAS DLLs. It is slower but fine
  for the reviewer's small memo chunks.
- For a supported CUDA GPU, omit `--cpu` and add
  `--tensor-core-fp32 --flash-fp32`.
- For a Vulkan build, use the `vulkan` executable and add `--vulkan`.
- The server exposes the JEV-compatible `POST /v1/systemone` route and an unauthenticated
  `GET /health` route. By default authentication is disabled. If you set `LAYA_API_KEY`
  in the **server** window, every request must send the same bearer value; in that case
  use the same value for `LAYA_API_KEY` in `.env`.

Check readiness:

```powershell
Invoke-RestMethod http://127.0.0.1:11435/health
```

#### D. Point `.env` at the server

```text
# System One Model
LAYA_API_KEY=laya
LAYA_BASE_URL=http://localhost:11435/v1/systemone
MODEL_NAME=laya
```

`LAYA_API_KEY` is a local value, not a paid cloud key; if server authentication is
disabled it is simply ignored. `MODEL_NAME` in this section is the reviewer model name
used by the app, not the Hugging Face checkpoint directory.

#### E. Verify the typed-decision contract

```powershell
python validate_setup.py --setup-only
```

This checks configuration presence, a real MCP stdio session, and one tiny Laya
question. It never prints credentials. If Laya is down, the reviewer falls back to
deterministic checks and the run still completes; the trace records the fallback.

Laya's context budget is small (~495 tokens), so `_laya_pass` splits the rendered memo
into sentence-aligned chunks of at most 1,200 characters. No extra setup is required.

> **Building from source (optional):** the release binary is enough for this project.
> If you want to compile Laya.cpp yourself on Windows, clone it with submodules and
> follow the upstream build/runtime docs; the Windows source build uses MSVC with a
> pinned vcpkg `x64-windows-static` triplet plus CMake/Ninja and either CUDA or Vulkan.
> The upstream `docs/releases.md` lists the exact runtime requirements. On macOS/Linux,
> use the equivalent release asset and the same `--server --host 127.0.0.1 --port 11435
> --model <model-store> --variant english` arguments.

### 2.5 Verify the installation

```powershell
python -m compileall -q team.py llm_client.py memory.py kanban.py mcp_server.py check_server.py baseline.py evaluate.py tests validate_setup.py
python -m unittest discover -s tests -v
python check_server.py          # real stdio MCP check, no API key
python validate_setup.py --setup-only
```

Expected: 75 unit tests pass, `check_server.py` lists both resources, reads both and
returns `search_corpus` snippets, and `validate_setup.py --setup-only` prints `PASS`.

## 3. Run

### 3.1 One-topic smoke test

```powershell
python -c "import json, team; r = team.run_topic('Assess rooftop solar installation trends in Northstar.', 'T01'); print(json.dumps({k: r[k] for k in ('status','turns','rejections','mcp_calls','total_tokens','compaction_count','trace_pattern_ok')}, indent=2))"
```

Expected: `status=completed`, four supervisor turns, three MCP calls, and
`trace_pattern_ok=true`. Inspect `traces/run-T01.jsonl` and `scratchpad/run-T01.json`.

### 3.2 Full evaluation

```powershell
python run_eval.py --output results/evaluation.json
```

`run_eval.py` applies the sectioned `.env` to the process environment (explicitly exported
values win), then calls the unmodified `evaluate.py` harness. The harness runs the
baseline and the team on all five fixed topics, writes `results/evaluation.json`, and
leaves `rubric_pass=null` for the manual review.

The direct form is also available once the credentials are exported:

```powershell
python evaluate.py --output results/evaluation.json
```

Re-running makes new paid model calls. Preserve or replace evidence consistently and note
the run date.

### 3.3 Evidence report

The Word evidence report is `Week18_HarleyDangan_MultiAgent_Project_Report.docx`.
Update it in Word after finalizing the evaluation, traces and scratchpads; the
architecture diagram is embedded in the report.

### 3.4 Stretch modes (all default-off)

| Flag | What it does | Run / evidence |
|---|---|---|
| `TEAM_REVIEW_MODE=vote` | Two independent Laya reviewer passes; both must accept (conservative split rule); one rejection per review round. | `$env:TEAM_REVIEW_MODE='vote'; python ...` → `results/vote_runs.json`; trace `reviewer/verdict` votes. |
| `TEAM_PLANNER=1` | Adds a planner above the supervisor (2–4 sub-questions); the supervisor still performs every handoff. | `$env:TEAM_PLANNER='1'; python ...` → `results/planner_runs.json`; trace `planner/plan`, `entry/plan_first`. |
| Kanban queue | Atomic claim/complete task queue with stale-lock recovery. | `python -m unittest tests.test_kanban -v`; module `kanban.py`. |
| `EXTRA_CORPUS_DIR=<folder>` | Exposes local `*.md`/`*.txt` notes as `corpus://extra/<stem>` and appends matching `EXnn` snippets when spare tool capacity remains. | `$env:EXTRA_CORPUS_DIR='<folder>'; python -m unittest tests.test_mcp_extra -v`. Graded runs keep it off because the rubric validates P01–P12 only. |

The Laya reviewer itself is the requested stretch: it runs in the default `single` mode
and is also the engine for vote mode. `EXTRA_CORPUS_DIR` is exposure-only and is not part
of the graded comparison.

## 4. Architecture and role boundaries

```text
START -> entry -> [planner*] -> supervisor -> researcher -> supervisor
                                      -> supervisor -> writer -> supervisor
                                      -> supervisor -> reviewer -> accept | revise -> writer ...
                                      -> END (completed | escalated_*)
```

* **Supervisor** — the only router. Each turn it asks the Main LLM with exactly three
  typed handoff tools, then validates the proposal against the deterministic policy.
  Policy always wins on disagreement; malformed output falls back to the policy. The
  8-turn and 3-rejection caps are enforced in code. Scratchpad is written atomically after
  every supervisor turn.
* **Researcher** — the only node using MCP. A genuine stdio client opens `mcp_server.py`,
  validates `search_corpus` and its input schema, runs 2–3 focused queries, deduplicates
  and validates `P\d{2}` sources, ranks by topic overlap, splits dense paragraphs, and
  returns 3–5 snippets. It never reads corpus files or calls the provider.
* **Writer** — shared state only. Produces JSON `{title, body, footnotes}`, body target
  ~250–285 words so the rendered memo stays in 250–350; one JSON repair attempt; usage
  recorded per call.
* **Reviewer** — memo + static rubric only. Deterministic hard checks (body and rendered
  length, citation presence/validity/footnote coverage, numeric-claim citations, tone,
  limitations) plus a Laya typed-decision pass over chunked excerpts. Hard failures always
  force `revise`; Laya unreachable falls back to deterministic checks with an explicit
  reason. It never sees snippets/topic/corpus.
* **Memory** — `messages` carries full prompts, responses and tool outputs. Each provider
  exchange is counted once at its provider-reported total (prompt-context messages are
  marked `counted=false`); local MCP output is estimated. Above 8,000 tokens the
  supervisor replaces old messages with one deterministic structured summary plus a small
  recent window. `last_compacted_message_count` makes a repeated call a no-op.
* **Resume** — `scratchpad/run-<id>.json` stores `pending_role`; `entry` re-enters the
  pending worker directly. Terminal runs are never silently restarted; invalid schemas
  are rejected with a log line.
* **Traces** — `traces/run-<id>.jsonl`, one JSON event per line (handoffs, MCP calls,
  verdicts, compaction, scratchpad writes, sanitized errors).

`total_tokens` sums provider-reported totals for chat calls and System One input+output;
if any call lacks usage it becomes `null` rather than a partial sum.

## 5. Validation matrix — every goal and stretch goal

| Goal / requirement | How to validate | Expected / evidence |
|---|---|---|
| R1 Supervisor + typed handoffs | `python -m unittest tests.test_team_logic.TestRoutingPolicy -v`; open a trace | Routing table passes; trace has `supervisor/handoff` events only through the three tools. |
| R1 caps (8 turns / 3 rejections) | `python -m unittest tests.test_team_logic.TestRoutingPolicy -v`; `tests/test_adapter.py` rejection tests | Third rejection → `escalated_rejections`; ninth turn → `escalated_turn_limit`; no fourth writer dispatch. |
| R2 Researcher boundary | `python check_server.py`; `python -m unittest tests.test_team_logic.TestMcpParsing -v` | Real stdio session, `search_corpus` schema, 3–5 validated snippets; researcher never opens corpus files. |
| R2 Writer boundary | `python -m unittest tests.test_adapter -v` | Writer receives shared state only; JSON memo validation and one repair path. |
| R2 Reviewer boundary | `python -m unittest tests.test_adapter -v` | Reviewer uses memo + `RUBRIC`; hard checks outrank Laya; fallback when Laya is down. |
| R3 MCP server/client | `python check_server.py`; `python -m unittest tests.test_mcp_extra -v` | Both resources listed/read; tool called; extra corpus test uses a real stdio server. |
| R4 Scratchpad + resume | `python -m unittest tests.test_memory tests.test_adapter.TestResume -v`; inspect `scratchpad/run-T02.before-resume.json` | Atomic envelope, schema/version checks, kill/restart re-enters pending worker, no duplicate research. |
| R5 Summary memory | `python -m unittest tests.test_memory -v`; inspect `traces/run-T04-smoke.jsonl` | Real `memory_compaction` event above 8,000 tokens; preserved fields; second call is a no-op; no duplicate summary. |
| R6 Evaluation | `python run_eval.py --output results/evaluation.json`; `results/evaluation_reviewed.json`; `results/comparison.md` | Five baseline and five team topics; per-topic tokens/status/turns/rejections; manual rubric pass/fail; ratio/counts. |
| DoD 1 five topics complete | `results/evaluation.json` | Team 5/5 `completed` (manual review confirms no unhandled exceptions). |
| DoD 2 trace pattern | `python -c "import team; print(team.run_topic(... )['trace_pattern_ok'])"`; traces | `supervisor → researcher → supervisor → writer → supervisor → reviewer → accept/revise`. |
| DoD 3 MCP invoked | Trace `researcher/mcp_query`; `mcp_calls` in evaluation JSON | At least one successful `search_corpus` call per run; saved evidence shows 3 per topic. |
| DoD 4 persistence/resume | `scratchpad/run-T02.before-resume.json`; `traces/run-T02.jsonl` `run/resume` + `entry/resume_worker` | Killed mid-run, restarted without repeating research; terminal runs not silently resumed. |
| DoD 5 compaction on longest topic | `traces/run-T01..T05.jsonl`; `traces/run-T04-smoke.jsonl`; `tests/test_memory.py` | Every core run fired once above 8,000; T04-smoke shows a second event after new messages; summary has topic/decisions/rejections/draft length; idempotence test passes. |
| DoD 6 error amplification ≤ 1.0 | `results/evaluation_reviewed.json` + `results/comparison.md` | Rubric-failure rates and counts reported; ratio ≤ 1.0 or honestly undefined; execution errors counted as failures. |
| Stretch Laya reviewer | `python validate_setup.py`; trace `reviewer/verdict` votes | Typed Laya votes recorded with decisions/confidences/chunks; hard checks remain authoritative. |
| Stretch democratic vote | `$env:TEAM_REVIEW_MODE='vote'; python ...`; `results/vote_runs.json` | Two independent passes, conservative aggregation, one rejection per round, extra tokens reported. |
| Stretch planner | `$env:TEAM_PLANNER='1'; python ...`; `results/planner_runs.json` | 2–4 sub-questions, supervisor still routes, extra tokens reported. |
| Stretch Kanban | `python -m unittest tests.test_kanban -v` | Concurrent claimers do not double-claim; stale locks recovered. |
| Stretch extra corpus | `$env:EXTRA_CORPUS_DIR='<folder>'; python -m unittest tests.test_mcp_extra -v` | Extra resource listed and searchable through real stdio; graded P01–P12 behavior unchanged. |

## 6. Saved evaluation

Produced 2026-12-12. Both systems used `LongCat-2.5` at temperature 0, the same five
topics/corpus, and `laya` for the team reviewer. The untouched harness output is
`results/evaluation.json`; manual decisions are in `results/evaluation_reviewed.json`.

| topic | baseline status | base words | base auto | team status | turns | rej. | MCP | team tokens | team words | team auto | rubric (base/team) |
|---|---|---:|---|---|---:|---:|---:|---:|---:|---|---|
| T01 | completed | 348 | pass | completed | 4 | 0 | 3 | 12,583 | 340 | pass | pass / pass |
| T02 | completed | 323 | pass | completed | 4 | 0 | 3 | 7,383 | 296 | pass | pass / pass |
| T03 | completed | **378** | **fail** | completed | 4 | 0 | 3 | 10,265 | 346 | pass | **fail** / pass |
| T04 | completed | 341 | pass | completed | 4 | 0 | 3 | 7,640 | 331 | pass | pass / pass |
| T05 | completed | 313 | pass | completed | 4 | 0 | 3 | 10,187 | 330 | pass | pass / pass |

Totals: baseline 21,252 tokens (5/5 completed); team 48,058 tokens (5/5 completed).
Execution failures are 0/5 for both → execution-based error amplification is **undefined
(0/0)**. Automatic-check failures are baseline 1/5 (T03 length) vs team 0/5 → **0.0**.
Manual rubric failures are baseline 1/5 vs team 0/5 → **0.0** (target ≤ 1.0 met).
Every team run fired compaction once (`compaction_count=1`) and recorded 3 MCP calls.
See `results/comparison.md` for counts, token caveats and stretch costs.

## 7. Evidence map

| What | Path |
|---|---|
| Untouched harness output | `results/evaluation.json` |
| Manual review copy / narrative | `results/evaluation_reviewed.json`, `results/manual_review.md` |
| Comparison / ratio / tokens | `results/comparison.md` |
| Memo copies | `results/memos/{baseline,team}-T0x.md` |
| Required traces | `traces/run-T01.jsonl` … `run-T05.jsonl` |
| Compaction demonstration | `traces/run-T04-smoke.jsonl`, `scratchpad/run-T04-smoke.json` |
| Scratchpads | `scratchpad/run-T01.json` … `run-T05.json` |
| Resume example | `scratchpad/run-T02.before-resume.json`; `traces/run-T02.jsonl` |
| Stretch vote / planner / Kanban / extra corpus | `results/vote_runs.json`, `results/planner_runs.json`, `tests/test_kanban.py`, `tests/test_mcp_extra.py` |
| Word evidence report | `Week18_HarleyDangan_MultiAgent_Project_Report.docx` |

## 8. Limitations and manual review

* The reviewer checks rubric surface (length, citation form/coverage, tone); it cannot
  verify factual support. `results/manual_review.md` and `results/evaluation_reviewed.json`
  record the review; the learner must confirm or override the assistant draft before
  submission.
* The baseline sees the whole corpus in one call; the team retrieves excerpts in several
  calls. Token and cost comparisons are indicative, not a controlled experiment. Cost per
  token is not exposed by the endpoint, so cost is not measured.
* Laya has a small context budget, so memos are reviewed in sentence-aligned chunks; a
  long memo means multiple votes. If Laya is unreachable the reviewer falls back to
  deterministic checks and the run is still honest about the fallback.
* The evaluator records only the error class for a failed provider call; failed runs are
  reported honestly and are not counted as successful completions.
* `EXTRA_CORPUS_DIR` is exposure-only; the graded rubric validates P01–P12, so `EXnn`
  citations cannot enter graded memos without a rubric change.

## 9. Packaging

Create the ZIP manually after the final run. Include code, tests, corpus/glossary, MCP
server/client, requirements, README, results, traces, scratchpads and the Word report.
Exclude `.env`, `.venv`, `.voc`, caches, the assignment PDF and any generated ZIPs. Do
not commit credentials.
