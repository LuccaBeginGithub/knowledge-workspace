import tempfile
import unittest
from pathlib import Path

from backend.config import ROOT, load_settings


class ConfigurationTests(unittest.TestCase):
    def test_config_matches_brief_and_blank_example(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        expected = Path(__file__).with_name("fixtures") / "phase_one_config.yaml"
        (root / "config.yaml").write_bytes(expected.read_bytes())
        (root / ".env").write_bytes((ROOT / ".env.example").read_bytes())
        self.assertEqual((root / ".env").read_text().splitlines(), [
            "OPENROUTER_API_KEY=", "MODEL_NAME=", "QDRANT_URL=", "LANGFUSE_PUBLIC_KEY=",
            "LANGFUSE_SECRET_KEY=", "LANGFUSE_HOST=",
        ])
        actual = load_settings(root)
        expected = load_settings()

        def assert_values(actual, expected):
            self.assertIs(type(actual), type(expected))
            self.assertEqual(actual, expected)
            if isinstance(actual, dict):
                for key in actual:
                    assert_values(actual[key], expected[key])
            if isinstance(actual, list):
                for value, expected_value in zip(actual, expected, strict=True):
                    assert_values(value, expected_value)

        self.assertEqual(len(actual.parameters), 11)
        phase_two = expected.parameters["qdrant"].pop("sparse_preprocessing")
        self.assertEqual(phase_two, {"name": "han_bigrams_dotted_firmware", "version": 1})
        self.assertIs(expected.parameters["parsing"].pop("browser_fallback"), False)
        self.assertIs(actual.parameters["parsing"].pop("browser_fallback"), True)
        self.assertEqual(expected.parameters["agent"].pop("workspace_models"),
                         ["deepseek/deepseek-v4.1-flash-1017", "z-ai/glm-5.3-flash"])
        self.assertEqual(expected.parameters["agent"].pop("final_answer_reserve_fraction"), 0.2)
        self.assertEqual(expected.parameters.pop("document_tools"), {"search_tokens": 2000, "read_chars": 4000, "outline_lines": 40})
        assert_values(actual.parameters, expected.parameters)
        self.assertFalse(actual.chat_configured)
        self.assertEqual(actual.qdrant_url, "http://127.0.0.1:6333")
