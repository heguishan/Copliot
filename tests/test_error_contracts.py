import unittest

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


if __name__ == "__main__":
    unittest.main()
