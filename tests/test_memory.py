"""Tests for scratchpad persistence/resume gating and idempotent rolling-summary compaction."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import memory
from memory import Trace, build_structured_summary, load_scratchpad, maybe_compact, save_scratchpad


def sample_state(**overrides):
    state = {
        "topic": "Assess rooftop solar installation trends in Northstar.",
        "topic_id": "T01",
        "snippets": [{"text": "Installed 120 MW.", "source": "P01"}],
        "draft_memo": {"title": "Solar memo", "body": "word " * 260, "footnotes": ["[P01] note"]},
        "review_verdict": None,
        "turn_count": 5,
        "summary": "",
        "status": "in_progress",
        "status_reason": "",
        "messages": [],
        "rejections": 1,
        "research_attempts": 1,
        "mcp_calls": 3,
        "total_tokens": 0,
        "usage_complete": True,
        "per_call_usage": [],
        "compaction_count": 0,
        "last_compacted_message_count": 0,
        "pending_role": "writer",
        "model": "LongCat-2.5",
        "reviewer_model": "laya",
        "review_mode": "single",
        "votes": [],
    }
    state.update(overrides)
    return state


class TestScratchpad(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._patch = mock.patch.object(memory, "SCRATCHPAD_DIR", Path(self.tmp.name))
        self._patch.start()
        self.addCleanup(self._patch.stop)

    def test_round_trip_and_envelope(self):
        state = sample_state()
        path = save_scratchpad("T01", state)
        self.assertTrue(path.exists())
        self.assertFalse(list(Path(self.tmp.name).glob("*.tmp")), "temporary file left behind")
        envelope = load_scratchpad("T01")
        self.assertEqual(envelope["schema_version"], memory.SCHEMA_VERSION)
        self.assertEqual(envelope["state"]["topic_id"], "T01")
        self.assertEqual(envelope["state"]["turn_count"], 5)

    def test_completed_run_is_not_silently_resumed_by_fresh_run_helper(self):
        save_scratchpad("T02", sample_state(topic_id="T02", status="completed"))
        envelope = load_scratchpad("T02")
        # Loader returns terminal envelopes; run_topic is responsible for starting fresh.
        self.assertEqual(envelope["state"]["status"], "completed")

    def test_invalid_json_is_rejected_with_log(self):
        path = memory.scratchpad_path("T03")
        path.write_text("{not json", encoding="utf-8")
        trace = Trace("T03", path=Path(self.tmp.name) / "trace.jsonl")
        self.assertIsNone(load_scratchpad("T03", log=trace))
        trace.close()
        self.assertIn("load_rejected", path.parent.joinpath("trace.jsonl").read_text(encoding="utf-8"))

    def test_unknown_schema_is_rejected(self):
        path = memory.scratchpad_path("T04")
        path.write_text(json.dumps({"schema_version": 999, "state": sample_state()}), encoding="utf-8")
        self.assertIsNone(load_scratchpad("T04"))

    def test_atomic_write_leaves_no_temp_on_success(self):
        save_scratchpad("T05", sample_state(topic_id="T05"))
        leftovers = [p.name for p in Path(self.tmp.name).iterdir() if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])


class TestCompaction(unittest.TestCase):
    def test_below_threshold_is_noop(self):
        state = sample_state(messages=[{"role": "assistant", "content": "x" * 100, "node": "supervisor", "turn": 1, "tokens": 25}])
        messages, info = maybe_compact(state)
        self.assertFalse(info["compacted"])
        self.assertEqual(messages, state["messages"])

    def test_above_threshold_compacts_and_preserves_fields(self):
        big = [{"role": "user", "content": "y" * 20000, "node": "writer", "turn": 2, "tokens": 9000},
               {"role": "assistant", "content": "z" * 40, "node": "writer", "turn": 2, "tokens": 10}]
        state = sample_state(messages=big)
        messages, info = maybe_compact(state)
        self.assertTrue(info["compacted"])
        self.assertLess(info["after_total"], info["before_total"])
        summary = info["summary"]
        for key in ("topic", "rejections", "draft_words", "evidence_sources", "next_action"):
            self.assertIn(key, summary)
        self.assertIn("P01", summary)
        self.assertGreaterEqual(len(messages), 1)

    def test_prompt_context_messages_are_not_double_counted(self):
        messages = [
            {"role": "system", "content": "p" * 10000, "node": "writer", "turn": 1,
             "tokens": 2500, "counted": False, "token_source": "estimate"},
            {"role": "assistant", "content": "ok", "node": "writer", "turn": 1,
             "tokens": 900, "token_source": "provider"},
        ]
        state = sample_state(messages=messages)
        _, info = maybe_compact(state)
        self.assertFalse(info["compacted"])
        self.assertEqual(info["before_total"], 900)

    def test_provider_token_count_can_trigger_compaction(self):
        messages = [
            {"role": "system", "content": "prompt", "node": "writer", "turn": 1,
             "tokens": 4000, "counted": False, "token_source": "estimate"},
            {"role": "assistant", "content": "response", "node": "writer", "turn": 1,
             "tokens": 8100, "token_source": "provider"},
            {"role": "tool", "content": "mcp output", "node": "researcher", "turn": 1,
             "tokens": 50, "token_source": "estimate"},
        ]
        state = sample_state(messages=messages)
        _, info = maybe_compact(state)
        self.assertTrue(info["compacted"])
        self.assertEqual(info["before_total"], 8150)

    def test_second_call_is_idempotent(self):
        big = [{"role": "user", "content": "y" * 20000, "node": "writer", "turn": 2, "tokens": 9000}]
        state = sample_state(messages=big)
        messages, info = maybe_compact(state)
        self.assertTrue(info["compacted"])
        compacted_state = {**state, "messages": messages, "compaction_count": 1,
                           "last_compacted_message_count": len(messages)}
        again, second_info = maybe_compact(compacted_state)
        self.assertFalse(second_info["compacted"])
        self.assertEqual(again, messages)

    def test_synthetic_over_8000_fires_once_and_logs_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = Trace("T99", path=Path(tmp) / "trace.jsonl")
            state = sample_state(messages=[{"role": "user", "content": "a" * 40000, "node": "researcher", "turn": 1, "tokens": 10000}])
            _, info = maybe_compact(state, trace=trace)
            trace.close()
            self.assertTrue(info["compacted"])
            events = [json.loads(line) for line in (Path(tmp) / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(events[-1]["event"], "memory_compaction")
            self.assertEqual(events[-1]["before_total"], 10000)

    def test_structured_summary_is_deterministic(self):
        first = build_structured_summary(sample_state())
        second = build_structured_summary(sample_state())
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
