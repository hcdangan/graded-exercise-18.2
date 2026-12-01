"""Tests for pure team helpers: memo rules, routing policy, retrieval, MCP parsing."""
import json
import tempfile
import types
import unittest
from pathlib import Path

import team
from team import (
    MAX_REJECTIONS,
    MAX_SUPERVISOR_TURNS,
    Memo,
    build_queries,
    count_words,
    extract_citations,
    extract_json_object,
    parse_mcp_snippets,
    render_memo,
    reviewer_hard_checks,
    routing_decision,
    select_snippets,
    validate_memo_shape,
)


def good_body():
    sentence = "This fictional market memo summarises the supplied evidence and notes its limitations. "
    body = (sentence * 24).strip()
    words = body.split()
    return " ".join(words[:256])


GOOD_MEMO = Memo(
    title="Rooftop solar in Northstar",
    body=good_body() + " Capacity reached 120 megawatts [P01], with residential additions of 15 megawatts [P02].",
    footnotes=["[P01] Regional installation total.", "[P02] Residential capacity change."],
)


def base_state(**overrides):
    state = {
        "topic": "Assess rooftop solar installation trends in Northstar.",
        "snippets": [],
        "draft_memo": None,
        "review_verdict": None,
        "turn_count": 0,
        "status": "in_progress",
        "rejections": 0,
        "research_attempts": 0,
        "mcp_calls": 0,
    }
    state.update(overrides)
    return state


class TestMemoRules(unittest.TestCase):
    def test_count_words_matches_evaluator_regex(self):
        self.assertEqual(count_words("[P01] Northstar's 5.40-credit cost"), 5)

    def test_render_includes_title_body_and_footnotes(self):
        rendered = render_memo(GOOD_MEMO)
        self.assertTrue(rendered.startswith("Rooftop solar in Northstar"))
        self.assertIn("Footnotes:", rendered)
        self.assertIn("[P02] Residential capacity change.", rendered)
        self.assertTrue(250 <= count_words(rendered) <= 350)

    def test_validate_shape_rejects_bad_types(self):
        memo, problems = validate_memo_shape({"title": "", "body": "x", "footnotes": []})
        self.assertIsNone(memo)
        self.assertTrue(problems)

    def test_extract_json_object_tolerates_fences(self):
        text = 'Here you go:\n```json\n{"title": "T", "body": "B", "footnotes": ["[P01] n"]}\n```'
        parsed = extract_json_object(text)
        self.assertEqual(parsed["title"], "T")

    def test_hard_checks_accept_good_memo(self):
        result = reviewer_hard_checks(GOOD_MEMO)
        self.assertEqual(result["failures"], [])
        self.assertEqual(result["metrics"]["cited_ids"], ["P01", "P02"])

    def test_hard_checks_flag_missing_citations_and_length(self):
        bad = Memo(title="t", body="too short body without citations", footnotes=[])
        failures = reviewer_hard_checks(bad)["failures"]
        self.assertTrue(any("length" in item for item in failures))
        self.assertTrue(any("citations" in item for item in failures))

    def test_hard_checks_flag_invalid_source_ids(self):
        memo = Memo(title="t", body=good_body() + " Claim [P99].", footnotes=["[P99] bogus"])
        failures = reviewer_hard_checks(memo)["failures"]
        self.assertTrue(any("invalid source IDs" in item for item in failures))

    def test_hard_checks_require_footnote_coverage(self):
        memo = Memo(title="t", body=good_body() + " Claim [P01].", footnotes=["[P02] orphan"])
        failures = reviewer_hard_checks(memo)["failures"]
        self.assertTrue(any("missing footnotes" in item for item in failures))
        self.assertTrue(any("absent from body" in item for item in failures))


class TestRoutingPolicy(unittest.TestCase):
    def test_initial_state_dispatches_researcher(self):
        target, reason, updates = routing_decision(base_state())
        self.assertEqual(target, "researcher")
        self.assertEqual(updates["pending_role"], "researcher")

    def test_snippets_only_dispatches_writer(self):
        target, _, updates = routing_decision(base_state(snippets=[{"text": "t", "source": "P01"}], research_attempts=1))
        self.assertEqual(target, "writer")

    def test_draft_without_verdict_dispatches_reviewer(self):
        target, _, _ = routing_decision(base_state(snippets=[{"text": "t", "source": "P01"}],
                                                   draft_memo=GOOD_MEMO, research_attempts=1))
        self.assertEqual(target, "reviewer")

    def test_accept_completes(self):
        target, _, updates = routing_decision(base_state(draft_memo=GOOD_MEMO,
                                                         review_verdict={"decision": "accept", "reasons": []}))
        self.assertEqual(target, team.END)
        self.assertEqual(updates["status"], "completed")

    def test_revise_increments_and_dispatches_writer(self):
        target, _, updates = routing_decision(base_state(rejections=1, draft_memo=GOOD_MEMO,
                                                         review_verdict={"decision": "revise", "reasons": ["fix"]}))
        self.assertEqual(target, "writer")
        self.assertEqual(updates["rejections"], 2)

    def test_third_rejection_escalates(self):
        target, _, updates = routing_decision(base_state(rejections=MAX_REJECTIONS - 1, draft_memo=GOOD_MEMO,
                                                         review_verdict={"decision": "revise", "reasons": ["fix"]}))
        self.assertEqual(target, team.END)
        self.assertEqual(updates["status"], "escalated_rejections")
        self.assertEqual(updates["rejections"], MAX_REJECTIONS)

    def test_no_evidence_after_attempt_escalates(self):
        target, _, updates = routing_decision(base_state(research_attempts=1))
        self.assertEqual(target, team.END)
        self.assertEqual(updates["status"], "escalated_no_evidence")

    def test_terminal_status_short_circuits(self):
        target, _, _ = routing_decision(base_state(status="completed"))
        self.assertEqual(target, team.END)

    def test_turn_cap_is_eight(self):
        self.assertEqual(MAX_SUPERVISOR_TURNS, 8)


class TestRetrievalHelpers(unittest.TestCase):
    def test_build_queries_unique_and_bounded(self):
        queries = build_queries("Assess rooftop solar installation trends in Northstar.")
        self.assertGreaterEqual(len(queries), 2)
        self.assertLessEqual(len(queries), 3)
        self.assertEqual(len({q.lower() for q in queries}), len(queries))

    def test_build_queries_uses_plan_sub_questions(self):
        plan = ["rooftop solar capacity", "residential installations", "battery storage"]
        queries = build_queries("Assess rooftop solar installation trends in Northstar.", plan=plan)
        self.assertEqual(queries, plan)

    def test_parse_plan_validation(self):
        self.assertEqual(team.parse_plan({"sub_questions": ["a", "b"]}), ["a", "b"])
        self.assertIsNone(team.parse_plan({"sub_questions": ["only one"]}))
        self.assertIsNone(team.parse_plan({"sub_questions": "nope"}))
        self.assertIsNone(team.parse_plan({}))

    def test_select_excludes_unrelated_padding(self):
        items = [
            {"text": "unrelated paragraph about buses", "source": "P11"},
            {"text": "rooftop solar grew in Northstar", "source": "P01"},
            {"text": "rooftop solar grew in Northstar", "source": "P01"},
            {"text": "residential rooftop solar additions", "source": "P02"},
        ]
        selected = select_snippets(items, "Assess rooftop solar installation trends in Northstar.", limit=5)
        self.assertEqual(len(selected), 2)
        self.assertEqual([s["source"] for s in selected], ["P01", "P02"])
        self.assertNotIn("P11", [s["source"] for s in selected])

    def test_select_splits_dense_paragraphs_to_reach_three(self):
        dense = {"text": "Solar capacity rose. Battery prices fell. Delivery costs rose.", "source": "P02"}
        selected = select_snippets([dense, {"text": "irrelevant", "source": "P11"}], "Assess rooftop solar and battery trends.")
        self.assertEqual(len(selected), 3)
        self.assertEqual({s["source"] for s in selected}, {"P02"})
        self.assertTrue(all(team.SOURCE_ID_RE.match(s["source"]) for s in selected))

    def test_select_drops_invalid_sources(self):
        items = [{"text": "solar claim", "source": "X99"}, {"text": "solar fact", "source": "P01"}]
        selected = select_snippets(items, "solar")
        self.assertEqual([s["source"] for s in selected], ["P01"])


class TestMcpParsing(unittest.TestCase):
    def _result(self, content_items=None, structured=None, is_error=False):
        return types.SimpleNamespace(
            content=content_items or [],
            structuredContent=structured,
            isError=is_error,
        )

    def test_parses_text_content_json(self):
        payload = json.dumps([{"text": "solar grew", "source": "P01"}])
        item = types.SimpleNamespace(type="text", text=payload)
        snippets = parse_mcp_snippets(self._result(content_items=[item]))
        self.assertEqual(snippets, [{"text": "solar grew", "source": "P01"}])

    def test_parses_one_object_per_text_content(self):
        # Real FastMCP shape observed via check_server.py: one TextContent per item.
        items = [
            types.SimpleNamespace(type="text", text=json.dumps({"text": "a", "source": "P01"})),
            types.SimpleNamespace(type="text", text=json.dumps({"text": "b", "source": "P02"})),
        ]
        snippets = parse_mcp_snippets(self._result(content_items=items))
        self.assertEqual([(s["text"], s["source"]) for s in snippets], [("a", "P01"), ("b", "P02")])

    def test_parses_concatenated_objects(self):
        payload = json.dumps({"text": "a", "source": "P01"}) + json.dumps({"text": "b", "source": "P02"})
        item = types.SimpleNamespace(type="text", text=payload)
        snippets = parse_mcp_snippets(self._result(content_items=[item]))
        self.assertEqual(len(snippets), 2)

    def test_empty_result_list_is_valid(self):
        item = types.SimpleNamespace(type="text", text="[]")
        self.assertEqual(parse_mcp_snippets(self._result(content_items=[item])), [])

    def test_parses_structured_content(self):
        snippets = parse_mcp_snippets(self._result(structured=[{"text": "t", "source": "P02"}]))
        self.assertEqual(snippets[0]["source"], "P02")

    def test_parses_structured_result_wrapper(self):
        # Real FastMCP shape observed over stdio: {"result": [ ... ]}.
        structured = {"result": [{"text": "a", "source": "P01"}, {"text": "b", "source": "P02"}]}
        snippets = parse_mcp_snippets(self._result(structured=structured))
        self.assertEqual([(s["text"], s["source"]) for s in snippets], [("a", "P01"), ("b", "P02")])

    def test_drops_invalid_items(self):
        payload = json.dumps([{"text": "ok", "source": "P01"}, {"text": "bad", "source": "ZZ"}, {"nope": 1}])
        item = types.SimpleNamespace(type="text", text=payload)
        snippets = parse_mcp_snippets(self._result(content_items=[item]))
        self.assertEqual(len(snippets), 1)

    def test_non_json_text_raises(self):
        item = types.SimpleNamespace(type="text", text="not json")
        with self.assertRaises(ValueError):
            parse_mcp_snippets(self._result(content_items=[item]))


class TestTracePattern(unittest.TestCase):
    def test_latest_run_window_is_used(self):
        import json as _json
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.jsonl"
            old = [{"node": "run", "event": "start"}, {"event": "handoff", "to": "writer"}]
            new = [{"node": "run", "event": "start"},
                   {"event": "handoff", "to": "researcher"},
                   {"event": "handoff", "to": "writer"},
                   {"event": "handoff", "to": "reviewer"}]
            path.write_text("\n".join(_json.dumps(record) for record in old + new), encoding="utf-8")
            self.assertTrue(team._trace_pattern_ok(path))

    def test_missing_worker_fails_pattern(self):
        import json as _json
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.jsonl"
            records = [{"node": "run", "event": "start"}, {"event": "handoff", "to": "researcher"}]
            path.write_text("\n".join(_json.dumps(record) for record in records), encoding="utf-8")
            self.assertFalse(team._trace_pattern_ok(path))


if __name__ == "__main__":
    unittest.main()
