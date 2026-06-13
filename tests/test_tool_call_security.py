import unittest
from types import SimpleNamespace
from unittest.mock import patch

from requests import Response

from tools.tool_use_hub import ToolUseHub, build_tool_request
from utils.http_security import ToolCallSecurityError, validate_tool_url


def make_tool(api_url="https://api.example.com", path="/items/{item_id}", method="post"):
    return SimpleNamespace(
        operationId="createItem",
        api_url=api_url,
        path=path,
        method=method,
        request_body=[
            SimpleNamespace(name="item_id", in_="path"),
            SimpleNamespace(name="q", in_="query"),
        ],
    )


class ToolCallSecurityTest(unittest.TestCase):
    def test_validate_tool_url_blocks_private_and_metadata_addresses(self):
        blocked_urls = [
            "http://127.0.0.1/admin",
            "http://localhost/admin",
            "http://169.254.169.254/latest/meta-data",
            "http://10.0.0.1/internal",
        ]

        for url in blocked_urls:
            with self.subTest(url=url):
                with self.assertRaises(ToolCallSecurityError):
                    validate_tool_url(url, allowed_domains=[], resolve_dns=False)

    def test_validate_tool_url_enforces_allowed_domains_when_configured(self):
        self.assertEqual(
            validate_tool_url(
                "https://api.example.com/v1/search",
                allowed_domains=["example.com"],
                resolve_dns=False,
            ),
            "https://api.example.com/v1/search",
        )

        with self.assertRaisesRegex(ToolCallSecurityError, "not in allowed domains"):
            validate_tool_url(
                "https://evil.example.net/v1/search",
                allowed_domains=["example.com"],
                resolve_dns=False,
            )

    def test_tool_use_rejects_private_tool_url_before_request(self):
        hub = ToolUseHub("test", allowed_domains=[], request_timeout=2, max_response_bytes=64)

        with patch("tools.tool_use_hub.requests.request") as request:
            response = hub.tool_use(make_tool(api_url="http://127.0.0.1"), {"item_id": "1"})

        self.assertEqual(response.status_code, 403)
        self.assertIn("blocked", response.text)
        request.assert_not_called()

    def test_tool_use_passes_timeout_to_requests(self):
        hub = ToolUseHub(
            "test",
            allowed_domains=["example.com"],
            request_timeout=2.5,
            max_response_bytes=64,
        )
        ok_response = Response()
        ok_response.status_code = 200
        ok_response._content = b"ok"
        ok_response.headers["X-Remaining-Calls"] = "9"

        with patch("tools.tool_use_hub.requests.request", return_value=ok_response) as request:
            response = hub.tool_use(
                make_tool(),
                {"item_id": "42", "q": "paper", "name": "rag"},
            )

        self.assertEqual(response.status_code, 200)
        request.assert_called_once()
        _, kwargs = request.call_args
        self.assertEqual(kwargs["timeout"], 2.5)
        self.assertEqual(kwargs["params"], {"q": "paper"})
        self.assertEqual(kwargs["json"], {"name": "rag"})

    def test_tool_use_returns_controlled_error_when_response_body_exceeds_limit(self):
        hub = ToolUseHub(
            "test",
            allowed_domains=["example.com"],
            request_timeout=2.5,
            max_response_bytes=2,
        )
        large_response = Response()
        large_response.status_code = 200
        large_response._content = b"too large"

        with patch("tools.tool_use_hub.requests.request", return_value=large_response):
            response = hub.tool_use(make_tool(), {"item_id": "42"})

        self.assertEqual(response.status_code, 413)
        self.assertIn("exceeds configured limit", response.text)

    def test_build_tool_request_splits_path_query_and_body_without_network(self):
        request_spec = build_tool_request(
            make_tool(),
            {"item_id": "42", "q": "paper", "name": "rag"},
            allowed_domains=["example.com"],
            resolve_dns=False,
        )

        self.assertEqual(request_spec.method, "POST")
        self.assertEqual(request_spec.url, "https://api.example.com/items/42")
        self.assertEqual(request_spec.params, {"q": "paper"})
        self.assertEqual(request_spec.json, {"name": "rag"})
        self.assertEqual(request_spec.audit["operationId"], "createItem")
        self.assertNotIn("X-API-Key", request_spec.audit)


if __name__ == "__main__":
    unittest.main()
