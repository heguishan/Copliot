import unittest
from pathlib import Path


class SessionAppContractsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Path("app.py").read_text(encoding="utf-8")

    def test_app_uses_pluggable_session_store_instead_of_raw_cache(self):
        self.assertIn("from utils.session_store import InMemorySessionStore", self.source)
        self.assertIn("session_store = InMemorySessionStore", self.source)
        self.assertNotIn("session_cache =", self.source)

    def test_login_auth_and_logout_use_session_store_methods(self):
        self.assertIn("session_store.create(", self.source)
        self.assertIn("session_store.get(token)", self.source)
        self.assertIn("session_store.revoke(token)", self.source)
        self.assertIn("session_store.is_revoked(", self.source)

    def test_auth_failures_use_structured_error_codes(self):
        self.assertIn("from utils.auth import build_auth_error_payload", self.source)
        self.assertIn("def auth_error_response(", self.source)
        for code in (
            "AUTH_REQUIRED",
            "AUTH_MALFORMED_TOKEN",
            "AUTH_TOKEN_EXPIRED",
            "AUTH_TOKEN_REVOKED",
            "AUTH_PERMISSION_DENIED",
        ):
            self.assertIn(code, self.source)


if __name__ == "__main__":
    unittest.main()
