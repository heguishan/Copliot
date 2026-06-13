import unittest

from utils.auth import AUTH_ERROR_MESSAGES, build_auth_error_payload
from utils.error_contract import build_error_payload


class ErrorContractTest(unittest.TestCase):
    def test_build_error_payload_exposes_stable_frontend_contract(self):
        payload = build_error_payload(
            code="VALIDATION_ERROR",
            message="query is required",
            request_id="req-123",
            details={"field": "query"},
        )

        self.assertEqual(payload["error"]["code"], "VALIDATION_ERROR")
        self.assertEqual(payload["error"]["message"], "query is required")
        self.assertEqual(payload["error"]["request_id"], "req-123")
        self.assertEqual(payload["error"]["details"], {"field": "query"})

    def test_build_error_payload_keeps_legacy_top_level_fields(self):
        payload = build_error_payload(
            code="AUTH_REQUIRED",
            message="missing token",
            request_id="req-456",
        )

        self.assertEqual(payload["code"], "AUTH_REQUIRED")
        self.assertEqual(payload["message"], "missing token")
        self.assertEqual(payload["request_id"], "req-456")
        self.assertEqual(payload["details"], {})

    def test_auth_error_payload_keeps_legacy_fields_and_nested_error(self):
        payload = build_auth_error_payload(
            "AUTH_TOKEN_EXPIRED",
            status_code=401,
            request_id="req-auth",
            details={"reason": "expired"},
        )

        self.assertEqual(payload["status"], 401)
        self.assertIsNone(payload["data"])
        self.assertEqual(payload["code"], "AUTH_TOKEN_EXPIRED")
        self.assertEqual(payload["error"]["code"], "AUTH_TOKEN_EXPIRED")
        self.assertEqual(payload["error"]["request_id"], "req-auth")
        self.assertEqual(payload["details"], {"reason": "expired"})

    def test_auth_error_codes_cover_token_and_permission_failures(self):
        expected_codes = {
            "AUTH_REQUIRED",
            "AUTH_MALFORMED_TOKEN",
            "AUTH_TOKEN_EXPIRED",
            "AUTH_TOKEN_REVOKED",
            "AUTH_PERMISSION_DENIED",
        }

        self.assertTrue(expected_codes.issubset(AUTH_ERROR_MESSAGES))


if __name__ == "__main__":
    unittest.main()
