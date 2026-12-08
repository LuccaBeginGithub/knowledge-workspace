import json
import tempfile
import unittest
from dataclasses import replace
from functools import partial
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from backend.agent.placeholder import double
from backend.config import load_settings
from backend.main import create_app
from fixtures.openrouter import RAW_BODY, RUN_INPUT, TEST_KEY, mock_chat


class AgentTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.settings = replace(load_settings(), data_dir=Path(directory.name), chat_key=TEST_KEY,
                                model_name="fixture-model", langfuse_public_key="", langfuse_secret_key="")

    def run_agent(self, mode=None, *, settings=None):
        app = create_app(settings or self.settings, chat_transport=httpx.MockTransport(partial(mock_chat, mode=mode)))
        with TestClient(app) as client:
            response = client.post("/agent/run", json=RUN_INPUT)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/event-stream"))
        self.assertNotIn(TEST_KEY, response.text)
        self.assertNotIn(RAW_BODY, response.text)
        self.assertNotIn("Authorization", response.text)
        return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]

    def test_streams_real_function_agent_tool_and_text(self):
        executed = []

        def tracked(value: int) -> int:
            """Double an integer."""
            executed.append(value)
            return double(value)

        tracked.__name__ = "double"
        with patch("backend.agent.placeholder.double", tracked):
            events = self.run_agent()
        self.assertEqual(executed, [21])
        self.assertEqual([event["type"] for event in events], [
            "RUN_STARTED", "TOOL_CALL_START", "TOOL_CALL_ARGS", "TOOL_CALL_END", "TOOL_CALL_RESULT",
            "TEXT_MESSAGE_START", "TEXT_MESSAGE_CONTENT", "TEXT_MESSAGE_CONTENT", "TEXT_MESSAGE_END", "RUN_FINISHED",
        ])
        self.assertEqual(events[0]["runId"], events[-1]["runId"])
        self.assertEqual(events[1]["toolCallName"], "double")
        self.assertEqual(json.loads(events[2]["delta"]), {"value": 21})
        self.assertTrue(all(event["toolCallId"] == "fixture-call" for event in events[1:5]))
        self.assertEqual(events[4]["content"], "42")
        self.assertEqual([events[6]["delta"], events[7]["delta"]], ["The result is ", "42."])

    def assert_failure(self, mode, code, status, *, settings=None):
        with self.assertLogs(level="INFO") as logs:
            events = self.run_agent(mode, settings=settings)
        self.assertEqual([event["type"] for event in events], ["RUN_STARTED", "RUN_ERROR"])
        error = events[-1]
        self.assertEqual(error["code"], code)
        self.assertEqual(error["metadata"]["status"], status)
        self.assertIn(error["metadata"]["requestId"], error["message"])
        output = "\n".join(logs.output)
        for banned in (TEST_KEY, RAW_BODY, "Authorization"):
            self.assertNotIn(banned, output)
        return error["metadata"]["requestId"]

    def test_mocked_rate_limit_has_provider_request_id(self):
        request_id = self.assert_failure("429", "rate_limited", 429)
        self.assertEqual(request_id, "fixture-rate-limit")

    def test_rate_limit_after_tool_result_ends_already_started_stream(self):
        with self.assertLogs(level="INFO") as logs:
            events = self.run_agent("late-429")
        self.assertEqual(events[0]["type"], "RUN_STARTED")
        result, error = events[-2:]
        self.assertEqual(result["type"], "TOOL_CALL_RESULT")
        self.assertEqual(result["content"], "42")
        self.assertEqual(error["type"], "RUN_ERROR")
        self.assertEqual(error["metadata"], {"status": 429, "requestId": "fixture-rate-limit"})
        for marker in (TEST_KEY, RAW_BODY, "Authorization"):
            self.assertNotIn(marker, "\n".join(logs.output))

    def test_mocked_timeout_has_local_request_id(self):
        request_id = self.assert_failure("timeout", "timeout", 504)
        self.assertRegex(request_id, r"^[0-9a-f]{32}$")

    def test_mocked_empty_answer_has_local_request_id(self):
        request_id = self.assert_failure("empty", "empty_answer", 502)
        self.assertRegex(request_id, r"^[0-9a-f]{32}$")

    def test_unconfigured_chat_returns_safe_terminal_event(self):
        for settings in (replace(self.settings, chat_key=""), replace(self.settings, model_name="")):
            with patch("backend.agent.stream.create_agent") as factory:
                self.assert_failure(None, "chat_unavailable", 503, settings=settings)
                factory.assert_not_called()
