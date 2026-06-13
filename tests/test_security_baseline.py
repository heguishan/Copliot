import logging
import unittest
from pathlib import Path

from utils.logger_config import SecretRedactionFilter


class SecurityBaselineTest(unittest.TestCase):
    def test_secret_redaction_filter_masks_tokens_and_api_keys(self):
        record = logging.LogRecord(
            name="copilot",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="access_token=abc.def.ghi API_key=sk-live-secret X-API-Key: hidden-value",
            args=(),
            exc_info=None,
        )

        SecretRedactionFilter().filter(record)

        rendered = record.getMessage()
        self.assertIn("access_token=<redacted>", rendered)
        self.assertIn("API_key=<redacted>", rendered)
        self.assertIn("X-API-Key: <redacted>", rendered)
        self.assertNotIn("abc.def.ghi", rendered)
        self.assertNotIn("sk-live-secret", rendered)
        self.assertNotIn("hidden-value", rendered)

    def test_login_form_does_not_ship_default_demo_credentials(self):
        html = Path("static/index.html").read_text(encoding="utf-8")

        self.assertNotIn('value="demo"', html)
        self.assertNotIn('value="123456"', html)
