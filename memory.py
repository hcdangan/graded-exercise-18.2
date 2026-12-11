"""Scratchpad persistence, rolling-summary compaction and JSONL tracing.

Scratchpad contract (AGENTS.md 6.2):

* ``scratchpad/run-<topic_id>.json`` holds an envelope with ``schema_version``,
  ``topic_id``, ``updated_at`` and the full serialisable state.
* Writes are atomic: a temporary file in the same directory is flushed, closed and
  ``os.replace``-d into place.
* Resume happens only for ``status == "in_progress"``; terminal runs are never
  silently restarted.

Compaction contract (AGENTS.md 6.6): when estimated message tokens exceed 8,000 the
supervisor replaces older messages with one deterministic structured summary plus a
small recent window.  ``last_compacted_message_count`` makes repeated calls no-ops.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
SCRATCHPAD_DIR = ROOT / "scratchpad"
TRACE_DIR = ROOT / "traces"

SCHEMA_VERSION = 1
COMPACTION_TOKEN_THRESHOLD = 8000
RECENT_WINDOW = 2

_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_-]+")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sanitize_topic_id(topic_id: str) -> str:
    safe = _SAFE_ID_RE.sub("_", topic_id.strip()).strip("_")
    return safe or "topic"


class Trace:
    """Append-only JSONL trace; one object per event."""

    def __init__(self, topic_id: str, path: Path | None = None):
        self.topic_id = topic_id
        self.path = Path(path) if path else TRACE_DIR / f"run-{sanitize_topic_id(topic_id)}.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self.path.open("a", encoding="utf-8")

    def event(self, node: str, event: str, **fields: Any) -> None:
        record = {"ts": now_iso(), "topic_id": self.topic_id, "node": node, "event": event}
        record.update(fields)
        self._handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._handle.flush()

    def close(self) -> None:
        if not self._handle.closed:
            self._handle.close()

    def __enter__(self) -> "Trace":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


# ---------------------------------------------------------------------------
# Scratchpad
# ---------------------------------------------------------------------------


def scratchpad_path(topic_id: str) -> Path:
    SCRATCHPAD_DIR.mkdir(parents=True, exist_ok=True)
    return SCRATCHPAD_DIR / f"run-{sanitize_topic_id(topic_id)}.json"


def save_scratchpad(topic_id: str, state: dict[str, Any]) -> Path:
    """Atomically persist the state envelope."""
    path = scratchpad_path(topic_id)
    envelope = {
        "schema_version": SCHEMA_VERSION,
        "topic_id": topic_id,
        "updated_at": now_iso(),
        "status": state.get("status"),
        "state": state,
    }
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(envelope, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    return path


def _validate_state(state: Any) -> bool:
    if not isinstance(state, dict):
        return False
    required = ("topic", "snippets", "draft_memo", "review_verdict", "turn_count", "summary", "status")
    return all(key in state for key in required)


def load_scratchpad(topic_id: str, *, log: Trace | None = None) -> dict[str, Any] | None:
    """Load a resumable (in-progress) scratchpad envelope, or ``None``.

    Invalid or unknown-schema files are rejected with a log line and left untouched.
    Terminal statuses are returned too so the caller can decide to start fresh; this
    function itself does not resume anything.
    """
    path = scratchpad_path(topic_id)
    if not path.exists():
        return None
    try:
        envelope = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        if log:
            log.event("scratchpad", "load_rejected", path=str(path), reason=type(exc).__name__)
        return None
    if not isinstance(envelope, dict) or envelope.get("schema_version") != SCHEMA_VERSION or not _validate_state(envelope.get("state")):
        if log:
            log.event("scratchpad", "load_rejected", path=str(path), reason="unknown_schema_or_invalid_state")
        return None
    return envelope


# ---------------------------------------------------------------------------
# Rolling-summary compaction
# ---------------------------------------------------------------------------


def estimate_message_tokens(message: dict[str, Any]) -> int:
    """Token count used by the 8,000-token compaction trigger.

    Messages that only carry prompt context for an exchange are marked
    ``counted: False`` so their text stays inspectable without double-counting
    the provider-reported total attached to the response message.
    """
    if message.get("counted") is False:
        return 0
    stored = message.get("tokens")
    if isinstance(stored, int) and stored >= 0:
        return stored
    return max(1, (len(str(message.get("content", ""))) + 3) // 4)


def build_structured_summary(state: dict[str, Any]) -> str:
    """Deterministic, reproducible summary built from state (cannot invent decisions)."""
    memo = state.get("draft_memo") or {}
    body = str(memo.get("body", "")) if isinstance(memo, dict) else ""
    verdict = state.get("review_verdict") or {}
    summary = {
        "topic": state.get("topic", ""),
        "topic_id": state.get("topic_id", ""),
        "turn_count": state.get("turn_count", 0),
        "rejections": state.get("rejections", 0),
        "research_attempts": state.get("research_attempts", 0),
        "mcp_calls": state.get("mcp_calls", 0),
        "compaction_count": state.get("compaction_count", 0),
        "status": state.get("status", "in_progress"),
        "status_reason": state.get("status_reason", ""),
        "decisions": [
            {"role": message.get("node"), "summary": _short(message.get("content", ""))}
            for message in state.get("messages", [])
            if message.get("role") == "assistant"
        ][-6:],
        "evidence_sources": sorted({snippet.get("source", "") for snippet in state.get("snippets", [])}),
        "draft_words": len(body.split()),
        "review_decision": verdict.get("decision") if isinstance(verdict, dict) else None,
        "pending_role": state.get("pending_role"),
        "next_action": _next_action(state),
    }
    return "STRUCTURED SUMMARY " + json.dumps(summary, ensure_ascii=False, sort_keys=True)


def _short(text: str, limit: int = 200) -> str:
    text = " ".join(str(text).split())
    return text[: limit - 1] + "…" if len(text) > limit else text


def _next_action(state: dict[str, Any]) -> str:
    status = state.get("status", "in_progress")
    if status != "in_progress":
        return f"terminal:{status}"
    if state.get("review_verdict") and state["review_verdict"].get("decision") == "accept":
        return "supervisor:complete"
    if not state.get("snippets"):
        return "supervisor:research" if state.get("research_attempts", 0) == 0 else "supervisor:escalate_no_evidence"
    if state.get("draft_memo") is None:
        return "supervisor:write"
    if state.get("review_verdict") is None:
        return "supervisor:review"
    return "supervisor:revise_or_escalate"


def maybe_compact(
    state: dict[str, Any],
    *,
    threshold: int = COMPACTION_TOKEN_THRESHOLD,
    trace: Trace | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return the (possibly compacted) message list and an info record.

    No-op when the estimated budget is within ``threshold`` or when nothing changed
    since the last compaction (idempotence guard).
    """
    messages = list(state.get("messages", []))
    before_total = sum(estimate_message_tokens(message) for message in messages)
    info: dict[str, Any] = {
        "compacted": False,
        "before_total": before_total,
        "after_total": before_total,
        "before_count": len(messages),
        "after_count": len(messages),
        "threshold": threshold,
        "token_basis": "provider_total_per_exchange_else_estimate",
    }
    if before_total <= threshold:
        return messages, info
    if state.get("last_compacted_message_count") == len(messages) and state.get("compaction_count", 0) > 0:
        return messages, info

    summary_text = build_structured_summary(state)
    summary_message = {
        "role": "system",
        "content": summary_text,
        "node": "supervisor",
        "turn": state.get("turn_count", 0),
        "tokens": max(1, (len(summary_text) + 3) // 4),
    }
    # Keep a small recent window, but never retain messages that alone would blow the
    # budget (their content also survives structurally in state, e.g. snippets).
    recent_budget = max(1, threshold // 4)
    recent: list[dict[str, Any]] = []
    for message in reversed(messages):
        if len(recent) >= RECENT_WINDOW:
            break
        if estimate_message_tokens(message) <= recent_budget:
            recent.insert(0, message)
    new_messages = [summary_message] + recent
    after_total = sum(estimate_message_tokens(message) for message in new_messages)
    info.update(
        {
            "compacted": True,
            "after_total": after_total,
            "after_count": len(new_messages),
            "summary": summary_text,
        }
    )
    if trace:
        trace.event(
            "supervisor",
            "memory_compaction",
            before_total=before_total,
            after_total=after_total,
            before_count=len(messages),
            after_count=len(new_messages),
            threshold=threshold,
            token_basis=info["token_basis"],
            summary=_short(summary_text, 400),
        )
    return new_messages, info
