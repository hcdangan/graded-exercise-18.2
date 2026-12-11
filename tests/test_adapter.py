"""Adapter-contract tests with mocked providers/MCP (no network, no subprocess)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import memory
import team
from llm_client import ChatResult, EndpointConfig, LayaResult, Settings
from team import run_topic


def make_memo():
    sentence = "This fictional market memo summarises the supplied evidence and notes its limitations. "
    body = (" ".join((sentence * 24).split()[:256])
            + " Capacity reached 120 megawatts [P01], with residential additions of 15 megawatts [P02].")
    return {"title": "Rooftop solar in Northstar", "body": body,
            "footnotes": ["[P01] Regional installation total.", "[P02] Residential capacity change."]}


SETTINGS = Settings(
    main=EndpointConfig(api_key="k", base_url="https://example.test/openai", model="LongCat-2.5", label="main"),
    system_one=EndpointConfig(api_key="l", base_url="http://localhost:11435/v1/systemone", model="laya", label="system_one"),
    provenance={},
)

ACCEPT_ANSWERS = {
    "verdict": {"type": "choice", "confidence": 0.9, "choice": "accept"},
    "citation_coverage": {"type": "choice", "choice": "complete"},
    "tone_structure": {"type": "choice", "choice": "acceptable"},
}
REVISE_ANSWERS = {
    "verdict": {"type": "choice", "confidence": 0.8, "choice": "revise"},
    "citation_coverage": {"type": "choice", "choice": "incomplete"},
    "tone_structure": {"type": "choice", "choice": "needs_work"},
}
MCP_SNIPPETS = [
    {"text": "In 2025 the region installed 120 megawatts of rooftop solar.", "source": "P01"},
    {"text": "Residential installations increased from 40 to 55 megawatts.", "source": "P02"},
    {"text": "Commercial installations increased from 60 to 65 megawatts.", "source": "P02"},
]
SOLAR_TOPIC = "Assess rooftop solar installation trends in Northstar."


class AdapterTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for attr in ("SCRATCHPAD_DIR", "TRACE_DIR"):
            patcher = mock.patch.object(memory, attr, Path(self.tmp.name))
            patcher.start()
            self.addCleanup(patcher.stop)
        team._COMPILED_GRAPH = None
        self._patches = [
            mock.patch.object(team, "load_settings", return_value=SETTINGS),
            mock.patch.object(team, "resolve_model", side_effect=lambda model, cfg, **kw: model),
            mock.patch.object(team, "chat", side_effect=self.fake_chat),
            mock.patch.object(team, "laya_decide", side_effect=self.fake_laya),
            mock.patch.object(team, "_run_async", side_effect=self.fake_run_async),
        ]
        for patcher in self._patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.laya_choices = ["accept"]
        self.chat_calls = 0

    def fake_run_async(self, coro):
        coro.close()
        return (MCP_SNIPPETS, [
            {"query": "q1", "limit": 5, "returned": 3, "sources": ["P01", "P02"]},
            {"query": "q2", "limit": 5, "returned": 2, "sources": ["P02"]},
        ])

    def fake_chat(self, config, messages, **kwargs):
        self.chat_calls += 1
        if kwargs.get("tools"):
            user = messages[-1]["content"]
            if '"snippets_count": 0' in user:
                name = "hand_off_to_researcher"
            elif '"has_draft": false' in user:
                name = "hand_off_to_writer"
            else:
                name = "hand_off_to_reviewer"
            return ChatResult(content="", usage={"total_tokens": 10}, model=config.model,
                              response_id="r", tool_calls=[{"name": name, "arguments": "{}"}])
        if "TOPIC:" not in messages[-1]["content"]:
            raise AssertionError("writer prompt missing TOPIC")
        return ChatResult(content=json.dumps(make_memo()), usage={"total_tokens": 20},
                          model=config.model, response_id="w")

    def fake_laya(self, config, state, questions, **kwargs):
        choice = self.laya_choices.pop(0) if self.laya_choices else "accept"
        answers = ACCEPT_ANSWERS if choice == "accept" else REVISE_ANSWERS
        return LayaResult(answers=answers, usage={"input_tokens": 50, "output_tokens": 0}, model="laya")


class TestHappyPath(AdapterTestCase):
    def test_completes_with_required_keys_and_metrics(self):
        result = run_topic("Assess rooftop solar installation trends in Northstar.", "T99")
        self.assertEqual(result["status"], "completed")
        self.assertIsInstance(result["memo"], str)
        self.assertIn("[P01]", result["memo"])
        self.assertEqual(result["mcp_calls"], 2)
        self.assertEqual(result["rejections"], 0)
        self.assertEqual(result["turns"], 4)
        self.assertEqual(result["total_tokens"], 150)  # 3 supervisor x10 + writer 20 + 2 Laya chunks x50
        self.assertTrue(result["trace_pattern_ok"])
        self.assertTrue(Path(result["scratchpad_path"]).exists())
        self.assertFalse(result["resumed"])

    def test_second_call_after_terminal_starts_fresh(self):
        run_topic(SOLAR_TOPIC, "T98")
        with mock.patch.object(team, "load_settings", return_value=SETTINGS):
            result = run_topic(SOLAR_TOPIC, "T98")
        self.assertFalse(result["resumed"])
        self.assertEqual(result["status"], "completed")


class TestRejectionFlow(AdapterTestCase):
    def test_two_revisions_then_accept_completes(self):
        # Each review pass covers two Laya chunks; consume two choices per round.
        self.laya_choices = ["revise", "revise", "revise", "revise", "accept", "accept"]
        result = run_topic(SOLAR_TOPIC, "T97")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["rejections"], 2)
        self.assertEqual(result["turns"], 8)

    def test_three_rejections_escalate(self):
        self.laya_choices = ["revise"] * 6
        result = run_topic(SOLAR_TOPIC, "T96")
        self.assertEqual(result["status"], "escalated_rejections")
        self.assertEqual(result["rejections"], 3)
        self.assertEqual(result["turns"], 8)
        self.assertTrue(result["memo"])  # best draft preserved with escalation status

    def test_no_evidence_escalates_without_memo(self):
        def empty_run_async(coro):
            coro.close()
            return ([], [{"query": "q", "limit": 5, "returned": 0, "sources": []}])

        with mock.patch.object(team, "_run_async", side_effect=empty_run_async):
            result = run_topic(SOLAR_TOPIC, "T95")
        self.assertEqual(result["status"], "escalated_no_evidence")
        self.assertEqual(result["memo"], "")


class TestVoteMode(AdapterTestCase):
    def test_split_vote_is_conservative_revise(self):
        self.laya_choices = ["accept", "accept", "revise", "revise"]
        with mock.patch.dict("os.environ", {"TEAM_REVIEW_MODE": "vote"}):
            result = run_topic(SOLAR_TOPIC, "T94")
        self.assertEqual(result["review_mode"], "vote")
        self.assertGreaterEqual(len(result["votes"]), 2)
        self.assertEqual([vote["decision"] for vote in result["votes"][:2]], ["accept", "revise"])
        self.assertEqual(result["status"], "completed")  # second round both accept

    def test_both_accept_accepts(self):
        self.laya_choices = ["accept", "accept"]
        with mock.patch.dict("os.environ", {"TEAM_REVIEW_MODE": "vote"}):
            result = run_topic(SOLAR_TOPIC, "T93")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(result["votes"]), 2)

    def test_vote_falls_back_to_deterministic_when_laya_down(self):
        from llm_client import ProviderError

        with mock.patch.object(team, "laya_decide", side_effect=ProviderError("system one down")):
            with mock.patch.dict("os.environ", {"TEAM_REVIEW_MODE": "vote"}):
                result = run_topic(SOLAR_TOPIC, "T88")
        self.assertEqual(result["status"], "completed")
        self.assertTrue(all(vote.get("error") for vote in result["votes"]))
        # A failed System One call may have consumed unreported tokens; the total is
        # deliberately null rather than a partial sum.
        self.assertIsNone(result["total_tokens"])


class TestPlannerMode(AdapterTestCase):
    def test_planner_decomposes_then_supervisor_routes(self):
        def planner_chat(config, messages, **kwargs):
            if not kwargs.get("tools") and "sub_questions" in messages[0]["content"]:
                return ChatResult(content=json.dumps({"sub_questions": ["rooftop solar capacity", "residential installations"]}),
                                  usage={"total_tokens": 15}, model=config.model, response_id="p")
            return self.fake_chat(config, messages, **kwargs)

        with mock.patch.dict("os.environ", {"TEAM_PLANNER": "1"}):
            with mock.patch.object(team, "chat", side_effect=planner_chat):
                result = run_topic(SOLAR_TOPIC, "T89")
        self.assertTrue(result["planner_mode"])
        self.assertEqual(len(result["plan"]), 2)
        self.assertEqual(result["status"], "completed")
        # planner 15 + 3 supervisor calls x10 + writer 20 + 2 Laya chunks x50
        self.assertEqual(result["total_tokens"], 165)


class TestResume(AdapterTestCase):
    def test_in_progress_scratchpad_resumes_at_pending_worker(self):
        mid = team._default_state(SOLAR_TOPIC, "T92", SETTINGS.main, "laya", "single")
        mid.update({"status": "in_progress", "turn_count": 2, "snippets": MCP_SNIPPETS,
                    "research_attempts": 1, "mcp_calls": 2, "pending_role": "writer"})
        memory.save_scratchpad("T92", mid)
        result = run_topic(SOLAR_TOPIC, "T92")
        self.assertTrue(result["resumed"])
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["turns"], 4)
        self.assertEqual(result["mcp_calls"], 2)  # researcher was not re-run


class TestFailures(AdapterTestCase):
    def test_writer_failure_records_error_and_reraises(self):
        original = self.fake_chat

        def exploding_chat(config, messages, **kwargs):
            if not kwargs.get("tools") and "TOPIC:" in messages[-1]["content"]:
                raise RuntimeError("writer down")
            return original(config, messages, **kwargs)

        with mock.patch.object(team, "chat", side_effect=exploding_chat):
            with self.assertRaises(RuntimeError):
                run_topic(SOLAR_TOPIC, "T91")
        envelope = memory.load_scratchpad("T91")
        self.assertEqual(envelope["state"]["status"], "error")

    def test_missing_usage_yields_none_total(self):
        def no_usage_chat(config, messages, **kwargs):
            result = self.fake_chat(config, messages, **kwargs)
            return ChatResult(content=result.content, usage=None, model=result.model,
                              response_id=result.response_id, tool_calls=result.tool_calls)

        with mock.patch.object(team, "chat", side_effect=no_usage_chat):
            result = run_topic(SOLAR_TOPIC, "T90")
        self.assertIsNone(result["total_tokens"])


if __name__ == "__main__":
    unittest.main()
