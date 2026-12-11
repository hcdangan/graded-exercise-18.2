"""One-command validation for the Week 18.2 multi-agent memo project.

Checks, in order:

1. Main LLM and System One (Laya) configuration presence (never prints values).
2. A real MCP stdio session: both resources, ``search_corpus`` schema and a call.
3. Optional Laya connectivity with a tiny typed-decision request.
4. Saved evidence: evaluation output, five traces, five scratchpads, compaction,
   review copy, stretch result files and the Word evidence report.

Usage::

    python validate_setup.py                 # full check (Laya + saved evidence)
    python validate_setup.py --setup-only    # fresh checkout: settings + MCP + Laya
    python validate_setup.py --no-laya       # skip the local model call
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from llm_client import ConfigurationError, laya_decide, load_settings

ROOT = Path(__file__).resolve().parent
EXPECTED_RESOURCES = {"corpus://market/corpus.csv", "corpus://market/glossary.md"}
TOPIC_IDS = [f"T0{i}" for i in range(1, 6)]


def _ok(label: str, detail: str = "") -> bool:
    print(f"PASS  {label}" + (f"  [{detail}]" if detail else ""))
    return True


def _fail(label: str, detail: str = "") -> bool:
    print(f"FAIL  {label}" + (f"  [{detail}]" if detail else ""))
    return False


def _skip(label: str, detail: str = "") -> bool:
    print(f"SKIP  {label}" + (f"  [{detail}]" if detail else ""))
    return True


def check_settings() -> tuple[bool, Any]:
    try:
        settings = load_settings(apply_environ=True)
    except ConfigurationError as exc:
        return _fail("model configuration", str(exc)), None
    ok = _ok(
        "Main LLM configuration",
        f"model={settings.main.model}; base_url={settings.main.base_url}",
    )
    if settings.system_one is None:
        ok = _fail("System One (Laya) configuration", "LAYA_API_KEY/LAYA_BASE_URL/LAYA_MODEL_NAME not set") and ok
    else:
        ok = _ok(
            "System One (Laya) configuration",
            f"model={settings.system_one.model}; base_url={settings.system_one.base_url}",
        ) and ok
    return ok, settings


async def _mcp_check() -> bool:
    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "mcp_server.py")])
    try:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                resources = await session.list_resources()
                uris = {str(resource.uri) for resource in resources.resources}
                missing = EXPECTED_RESOURCES - uris
                if missing:
                    return _fail("MCP resources", "missing " + ", ".join(sorted(missing)))
                _ok("MCP resources", ", ".join(sorted(uris)))

                tools = await session.list_tools()
                exposed = {tool.name: tool for tool in tools.tools}
                if "search_corpus" not in exposed:
                    return _fail("MCP tool", "search_corpus not exposed")
                schema = getattr(exposed["search_corpus"], "inputSchema", {}) or {}
                properties = schema.get("properties", {}) if isinstance(schema, dict) else {}
                if "query" not in properties or "limit" not in properties:
                    return _fail("MCP tool schema", "query/limit missing")
                _ok("MCP tool schema", "search_corpus(query, limit)")

                result = await session.call_tool("search_corpus", {"query": "solar", "limit": 3})
                if result.isError:
                    return _fail("MCP search_corpus call", "tool returned isError")
                from team import parse_mcp_snippets

                snippets = parse_mcp_snippets(result)
                if not snippets:
                    return _fail("MCP search_corpus call", "no parsed snippets")
                invalid = sorted({snippet["source"] for snippet in snippets if not snippet["source"].startswith("P")})
                if invalid:
                    return _fail("MCP source IDs", ", ".join(invalid))
                _ok("MCP search_corpus call", f"{len(snippets)} snippets from {sorted({s['source'] for s in snippets})}")
                return True
    except Exception as exc:  # noqa: BLE001 - validation reports the class only
        return _fail("MCP stdio session", type(exc).__name__)


def check_laya(settings: Any) -> bool:
    if settings is None or settings.system_one is None:
        return _skip("Laya connectivity", "System One not configured")
    state = {
        "memo_chunk": "The fictional pilot reported 10 units in 2025 [P01]. Limitation: one year only.",
        "rubric": "1. Quantitative claims carry [Pxx] citations.\n2. Limitations are acknowledged.",
    }
    questions = {
        "verdict": {
            "instructions": "Decide whether this excerpt satisfies the rubric.",
            "type": "choice",
            "criteria": ["accept", "revise"],
        }
    }
    try:
        result = laya_decide(settings.system_one, state, questions, timeout=90.0)
    except Exception as exc:  # noqa: BLE001 - validation reports the class only
        return _fail("Laya connectivity", type(exc).__name__)
    choice = (result.answers.get("verdict") or {}).get("choice")
    if choice not in {"accept", "revise"}:
        return _fail("Laya typed answer", f"unexpected payload {result.answers!r}"[:200])
    _ok("Laya connectivity", f"model={result.model}; verdict={choice}")
    return True


def check_evidence() -> bool:
    ok = True
    evaluation = ROOT / "results/evaluation.json"
    if not evaluation.exists():
        ok = _fail("evaluation.json", "missing")
    else:
        data = json.loads(evaluation.read_text(encoding="utf-8"))
        team_runs = data.get("multi_agent", [])
        completed = [run for run in team_runs if run.get("status") == "completed"]
        _ok("evaluation.json", f"team completed {len(completed)}/{len(team_runs)}")
        if len(completed) != 5:
            ok = _fail("team completion", f"{len(completed)}/5 completed")

    for topic_id in TOPIC_IDS:
        trace = ROOT / "traces" / f"run-{topic_id}.jsonl"
        scratch = ROOT / "scratchpad" / f"run-{topic_id}.json"
        if not trace.exists():
            ok = _fail(f"trace {topic_id}", "missing")
            continue
        records = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines() if line.strip()]
        start = 0
        for index, record in enumerate(records):
            if record.get("node") == "run" and record.get("event") in {"start", "resume"}:
                start = index
        latest = records[start:]
        handoffs = [record.get("to") for record in latest if record.get("event") == "handoff"]
        mcp_queries = [record for record in latest if record.get("event") == "mcp_query"]
        if not (handoffs and handoffs[0] == "researcher" and "writer" in handoffs and "reviewer" in handoffs):
            ok = _fail(f"trace pattern {topic_id}", "missing supervisor->worker handoffs")
        elif not mcp_queries:
            ok = _fail(f"MCP evidence {topic_id}", "no mcp_query event")
        else:
            _ok(f"trace {topic_id}", f"handoffs={handoffs}; mcp_queries={len(mcp_queries)}")
        if not scratch.exists():
            ok = _fail(f"scratchpad {topic_id}", "missing")
        else:
            envelope = json.loads(scratch.read_text(encoding="utf-8"))
            if envelope.get("schema_version") != 1 or "state" not in envelope:
                ok = _fail(f"scratchpad {topic_id}", "bad schema")
            else:
                _ok(f"scratchpad {topic_id}", f"status={envelope['state'].get('status')}")

    compaction_files = list((ROOT / "traces").glob("run-*.jsonl"))
    compaction = []
    for path in compaction_files:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            if record.get("event") == "memory_compaction":
                compaction.append((path.name, record.get("before_total"), record.get("after_total")))
    if compaction:
        _ok("compaction evidence", f"{len(compaction)} event(s), first={compaction[0]}")
    else:
        ok = _fail("compaction evidence", "no memory_compaction event in traces")

    reviewed = ROOT / "results/evaluation_reviewed.json"
    if reviewed.exists():
        _ok("manual review copy", "results/evaluation_reviewed.json")
    else:
        ok = _fail("manual review copy", "missing results/evaluation_reviewed.json")

    for name in ("vote_runs.json", "planner_runs.json"):
        path = ROOT / "results" / name
        if path.exists():
            _ok(f"stretch evidence {name}", "present")
        else:
            ok = _fail(f"stretch evidence {name}", "missing")

    report = ROOT / "Week18_HarleyDangan_MultiAgent_Project_Report.docx"
    if report.exists():
        _ok("Word evidence report", str(report))
    else:
        ok = _fail("Word evidence report", "missing")
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-laya", action="store_true", help="skip the local System One (Laya) call")
    parser.add_argument("--setup-only", action="store_true", help="skip saved-evidence checks")
    args = parser.parse_args()

    ok, settings = check_settings()
    ok = asyncio.run(_mcp_check()) and ok
    if args.no_laya:
        _skip("Laya connectivity", "--no-laya")
    else:
        ok = check_laya(settings) and ok
    if args.setup_only:
        _skip("saved evidence", "--setup-only")
    else:
        ok = check_evidence() and ok
    print("\nRESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
