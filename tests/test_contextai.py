import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from google.genai.errors import APIError

import app as contextai_app
import context_manager
import gemini_service
import storage


class ContextManagerTests(unittest.TestCase):
    def test_selects_newest_messages_and_reports_used_count(self):
        messages = [
            {"role": "user", "content": "old"},
            {"role": "assistant", "content": "older answer"},
            {"role": "user", "content": "recent"},
        ]
        result = context_manager.combine_context(
            context_manager.empty_profile(),
            messages,
            "follow up",
            message_limit=2,
            max_characters=6000,
        )
        self.assertEqual([item["content"] for item in result["messages"]], ["older answer", "recent"])
        self.assertEqual(result["inspector"]["included_message_count"], 2)
        self.assertEqual(result["inspector"]["current_question"], "follow up")

    def test_drops_old_messages_to_respect_context_budget(self):
        history = [{"role": "user", "content": "x" * 2500} for _ in range(5)]
        result = context_manager.combine_context(
            context_manager.empty_profile(),
            history,
            "question",
            message_limit=5,
            max_characters=6000,
        )
        self.assertLessEqual(len(result["prompt"]), 6000)
        self.assertLess(result["inspector"]["included_message_count"], 5)

    def test_bounds_prompt_with_escaped_profile_content(self):
        profile = dict(context_manager.empty_profile(), interests="\n" * 1500)
        result = context_manager.combine_context(
            profile,
            [],
            "question",
            max_characters=6000,
        )
        self.assertLessEqual(len(result["prompt"]), 6000)


class GeminiResponseTests(unittest.TestCase):
    def test_validates_and_normalizes_structured_response(self):
        result = gemini_service.validate_model_response(
            json.dumps(
                {
                    "answer": "  A useful answer  ",
                    "context_used": [" User profile ", ""],
                    "suggestions": [" Next step ", " ", "More", "Extra"],
                }
            )
        )
        self.assertEqual(result, {
            "answer": "A useful answer",
            "context_used": ["User profile"],
            "suggestions": ["Next step", "More", "Extra"],
        })

    def test_rejects_malformed_or_wrong_shape_response(self):
        for raw in ("not json", '{"answer": "missing fields"}'):
            with self.subTest(raw=raw):
                with self.assertRaises(gemini_service.GeminiResponseError):
                    gemini_service.validate_model_response(raw)

    @patch.dict("os.environ", {"GEMINI_API_KEY": "invalid-test-key"})
    @patch("google.genai.Client")
    def test_invalid_key_api_error_is_wrapped_without_leaking_details(self, client_class):
        sdk_error = APIError(
            401,
            {"error": {"message": "API key invalid-test-key was rejected"}},
        )
        client_class.return_value.models.generate_content.side_effect = sdk_error

        with self.assertRaises(gemini_service.GeminiAPIError) as raised:
            gemini_service.generate_response("test prompt")

        self.assertEqual(raised.exception.status_code, 401)
        self.assertEqual(raised.exception.error_type, "APIError")
        self.assertNotIn("invalid-test-key", str(raised.exception))


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.profile_path = storage.PROFILE_PATH
        self.memory_path = storage.MEMORY_PATH
        storage.PROFILE_PATH = Path(self.temp_dir.name) / "profile.json"
        storage.MEMORY_PATH = Path(self.temp_dir.name) / "memory.json"
        contextai_app.app.config["TESTING"] = True
        self.client = contextai_app.app.test_client()

    def tearDown(self):
        storage.PROFILE_PATH = self.profile_path
        storage.MEMORY_PATH = self.memory_path
        self.temp_dir.cleanup()

    @patch("app.generate_response")
    def test_profile_chat_follow_up_persistence_and_clear(self, generate):
        generate.side_effect = [
            {"answer": "Start with Python.", "context_used": ["User profile"], "suggestions": []},
            {"answer": "Build a small tracker.", "context_used": ["Previous conversation"], "suggestions": ["Add tests"]},
        ]
        profile = dict(context_manager.empty_profile(), name="Rae", career_goals="Become a developer")
        saved = self.client.post("/api/profile", json={"profile": profile})
        self.assertEqual(saved.status_code, 200)

        first = self.client.post("/api/chat", json={"question": "What should I learn?"})
        second = self.client.post("/api/chat", json={"question": "What project should I build?"})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json["context"]["included_message_count"], 2)
        self.assertEqual(len(self.client.get("/api/history").json["messages"]), 4)
        self.assertEqual(self.client.get("/api/context").json["context"]["current_question"], "What project should I build?")

        self.assertEqual(self.client.delete("/api/history").status_code, 200)
        self.assertEqual(self.client.get("/api/history").json["messages"], [])
        self.assertIsNone(self.client.get("/api/context").json["context"].get("current_question") or None)

    def test_invalid_question_and_profile_are_rejected(self):
        self.assertEqual(self.client.post("/api/chat", json={"question": " "}).status_code, 400)
        self.assertEqual(self.client.post("/api/profile", json={"profile": {"name": 42}}).status_code, 400)

    @patch.dict("os.environ", {"GEMINI_API_KEY": ""})
    def test_chat_without_profile_and_missing_key_returns_configuration_error(self):
        response = self.client.post("/api/chat", json={"question": "How do I get started?"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("GEMINI_API_KEY", response.json["error"])
        snapshot = self.client.get("/api/context").json["context"]
        self.assertFalse(snapshot["profile_included"])
        self.assertEqual(snapshot["included_message_count"], 0)
        self.assertEqual(snapshot["current_question"], "How do I get started?")

    @patch("app.generate_response", side_effect=gemini_service.GeminiResponseError())
    def test_malformed_model_response_is_not_returned_to_client(self, _generate):
        response = self.client.post("/api/chat", json={"question": "Hello"})
        self.assertEqual(response.status_code, 502)
        self.assertIn("could not be validated", response.json["error"])

    @patch("app.generate_response", side_effect=gemini_service.GeminiAPIError(401))
    def test_invalid_api_key_error_is_safely_reported(self, _generate):
        response = self.client.post("/api/chat", json={"question": "Hello"})
        self.assertEqual(response.status_code, 502)
        self.assertIn("GEMINI_API_KEY", response.json["error"])

    @patch("app.generate_response", side_effect=gemini_service.GeminiAPIError(404))
    def test_unknown_gemini_model_has_actionable_error(self, _generate):
        response = self.client.post("/api/chat", json={"question": "Hello"})
        self.assertEqual(response.status_code, 502)
        self.assertIn("GEMINI_MODEL", response.json["error"])

    @patch("app.generate_response", side_effect=gemini_service.GeminiAPIError(429))
    def test_rate_limit_has_retry_status(self, _generate):
        response = self.client.post("/api/chat", json={"question": "Hello"})
        self.assertEqual(response.status_code, 429)
        self.assertIn("rate-limiting", response.json["error"])


if __name__ == "__main__":
    unittest.main()
