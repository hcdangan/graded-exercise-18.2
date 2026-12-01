"""Tests for .env section parsing, settings precedence, model resolution and clients."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from llm_client import (
    ChatResult,
    ConfigurationError,
    EndpointConfig,
    LayaResult,
    ProviderError,
    estimate_tokens,
    laya_decide,
    chat,
    load_settings,
    parse_env_sections,
    resolve_model,
)

ENV_TEXT = """# Main LLM
MODEL_API_KEY=main-key
MODEL_BASE_URL=https://example.test/openai
MODEL_NAME=Main-Model

# System One Model
LAYA_API_KEY=laya-key
LAYA_BASE_URL=http://localhost:11435/v1/systemone
MODEL_NAME=laya
"""


class TestEnvParsing(unittest.TestCase):
    def test_sections_keep_duplicate_keys_apart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text(ENV_TEXT, encoding="utf-8")
            sections = parse_env_sections(path)
        self.assertEqual(sections["Main LLM"]["MODEL_NAME"], "Main-Model")
        self.assertEqual(sections["System One Model"]["MODEL_NAME"], "laya")

    def test_load_settings_prefers_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text(ENV_TEXT, encoding="utf-8")
            with mock.patch.dict("os.environ", {"MODEL_NAME": "env-model"}, clear=False):
                settings = load_settings(path)
        self.assertEqual(settings.main.model, "env-model")
        self.assertEqual(settings.system_one.model, "laya")
        self.assertEqual(settings.provenance["MODEL_NAME"], "environment")

    def test_load_settings_missing_main_config_raises_without_leaking_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text("# Main LLM\nMODEL_API_KEY=\n", encoding="utf-8")
            with mock.patch.dict("os.environ", {}, clear=True):
                with self.assertRaises(ConfigurationError) as ctx:
                    load_settings(path)
        message = str(ctx.exception)
        self.assertIn("MODEL_API_KEY", message)
        self.assertNotIn("main-key", message)


class TestModelResolution(unittest.TestCase):
    def setUp(self):
        self.config = EndpointConfig(api_key="k", base_url="https://example.test/openai", model="X", label="main")

    def test_exact_catalog_match(self):
        with mock.patch("llm_client.fetch_model_ids", return_value=["LongCat-2.5", "LongCat-2.0"]):
            self.assertEqual(resolve_model("LongCat-2.5", self.config), "LongCat-2.5")

    def test_wildcard_prefers_exact_base(self):
        with mock.patch("llm_client.fetch_model_ids", return_value=["LongCat-2.5-Preview", "LongCat-2.5", "LongCat-2.0"]):
            self.assertEqual(resolve_model("LongCat-2.5*", self.config), "LongCat-2.5")

    def test_unknown_model_lists_valid_ids(self):
        with mock.patch("llm_client.fetch_model_ids", return_value=["LongCat-2.5"]):
            with self.assertRaises(ConfigurationError) as ctx:
                resolve_model("longcat", self.config)
        self.assertIn("LongCat-2.5", str(ctx.exception))


class TestClients(unittest.TestCase):
    def _bytes(self, payload):
        return 200, json.dumps(payload).encode("utf-8")

    def test_chat_parses_content_parts_and_tool_calls(self):
        payload = {
            "id": "resp-1",
            "model": "LongCat-2.5",
            "choices": [{"message": {"content": [{"type": "text", "text": "hello"}],
                                      "tool_calls": [{"function": {"name": "hand_off_to_writer", "arguments": "{}"}}]}}],
            "usage": {"total_tokens": 12},
        }
        with mock.patch("llm_client._request", return_value=self._bytes(payload)):
            result = chat(EndpointConfig("k", "https://x.test", "LongCat-2.5", "main"), [{"role": "user", "content": "hi"}])
        self.assertEqual(result.content, "hello")
        self.assertEqual(result.tool_calls[0]["name"], "hand_off_to_writer")
        self.assertEqual(result.usage["total_tokens"], 12)

    def test_chat_usage_missing_is_none(self):
        payload = {"choices": [{"message": {"content": "hi"}}]}
        with mock.patch("llm_client._request", return_value=self._bytes(payload)):
            result = chat(EndpointConfig("k", "https://x.test", "m", "main"), [])
        self.assertIsNone(result.usage)

    def test_provider_error_is_sanitized(self):
        with mock.patch("llm_client._request", side_effect=ProviderError("Provider returned HTTP 401 for POST url")):
            with self.assertRaises(ProviderError) as ctx:
                chat(EndpointConfig("k", "https://x.test", "m", "main"), [])
        self.assertNotIn("Bearer", str(ctx.exception))

    def test_laya_decide_parses_answers(self):
        payload = {"model": "laya", "answers": {"verdict": {"type": "choice", "choice": "accept"}},
                   "usage": {"input_tokens": 30, "output_tokens": 0}}
        with mock.patch("llm_client._request", return_value=self._bytes(payload)):
            result = laya_decide(EndpointConfig("k", "http://localhost/v1/systemone", "laya", "system_one"),
                                 {"memo": "m"}, {"verdict": {"instructions": "i", "type": "choice", "criteria": ["accept", "revise"]}})
        self.assertEqual(result.answers["verdict"]["choice"], "accept")
        self.assertEqual(result.usage["input_tokens"], 30)

    def test_laya_decide_rejects_payload_without_answers(self):
        with mock.patch("llm_client._request", return_value=self._bytes({"model": "laya"})):
            with self.assertRaises(ProviderError):
                laya_decide(EndpointConfig("k", "http://l", "laya", "system_one"), {}, {})

    def test_estimate_tokens_is_positive(self):
        self.assertGreaterEqual(estimate_tokens(""), 1)
        self.assertEqual(estimate_tokens("abcd"), 1)


if __name__ == "__main__":
    unittest.main()
