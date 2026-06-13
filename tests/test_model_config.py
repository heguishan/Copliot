import os
import importlib
import unittest
from unittest.mock import patch

from utils import config


class ModelConfigTest(unittest.TestCase):
    def test_chat_model_name_is_forced_to_qwen36_plus(self):
        with patch.dict(os.environ, {"model_name": "qwen-max-0919"}, clear=False):
            self.assertEqual(config.resolve_chat_model_name(), "qwen3.6-plus-2026-04-02")

    def test_api_key_accepts_uppercase_api_key_alias(self):
        with patch.dict(
            os.environ,
            {
                "API_key": "from-uppercase-api-key",
            },
            clear=True,
        ):
            self.assertEqual(config.resolve_model_api_key(), "from-uppercase-api-key")

    def test_production_secret_key_must_be_explicit_and_strong(self):
        with self.assertRaisesRegex(RuntimeError, "SECRET_KEY"):
            config.resolve_secret_key("", production=True)

        with self.assertRaisesRegex(RuntimeError, "SECRET_KEY"):
            config.resolve_secret_key("zhipocopilot@zhipo.com", production=True)

        strong_secret = "a" * 32
        self.assertEqual(
            config.resolve_secret_key(strong_secret, production=True),
            strong_secret,
        )

    def test_missing_required_config_error_does_not_leak_secret_values(self):
        with self.assertRaisesRegex(RuntimeError, "Missing required configuration") as caught:
            config.validate_required_config(
                {
                    "sim_api_key": "secret-sim-value",
                    "model_api_key": "",
                    "model_base_url": "",
                }
            )

        message = str(caught.exception)
        self.assertIn("model_api_key", message)
        self.assertIn("model_base_url", message)
        self.assertNotIn("secret-sim-value", message)

    def test_config_helpers_import_without_runtime_validation(self):
        with patch.dict(os.environ, {}, clear=True):
            reloaded = importlib.reload(config)

        self.assertEqual(reloaded.resolve_chat_model_name(), "qwen3.6-plus-2026-04-02")


if __name__ == "__main__":
    unittest.main()
