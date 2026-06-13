import ast
import unittest
from pathlib import Path


class AppContractsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Path("app.py").read_text(encoding="utf-8")
        cls.module = ast.parse(cls.source)

    def test_task_cleanup_and_plan_confirmation_routes_exist(self):
        routes = set()
        for node in ast.walk(self.module):
            if not isinstance(node, ast.FunctionDef):
                continue
            for decorator in node.decorator_list:
                if (
                    isinstance(decorator, ast.Call)
                    and isinstance(decorator.func, ast.Attribute)
                    and decorator.func.attr == "route"
                    and decorator.args
                    and isinstance(decorator.args[0], ast.Constant)
                ):
                    routes.add(decorator.args[0].value)

        self.assertIn("/clear_incomplete_tasks", routes)
        self.assertIn("/api_planning/confirm", routes)
        self.assertNotIn("/vibe_tool_recommendation", routes)

    def test_permission_aliases_include_new_planning_endpoints(self):
        self.assertIn('"clear_incomplete_tasks"', self.source)
        self.assertIn('"api_planning_confirm"', self.source)
        self.assertNotIn('"vibe_tool_recommendation"', self.source)

    def test_planning_router_injects_local_query_rewriter(self):
        self.assertIn("from vibe_recommendation.query_rewriter import QueryRewriter", self.source)
        self.assertIn("QueryRewriter(", self.source)
        self.assertIn("local_api=LargeLanguageModel(model_base_url, model_api_key)", self.source)

    def test_api_planning_allows_only_simple_and_planning_modes(self):
        self.assertIn('mode in {"simple", "planning"}', self.source)
        self.assertNotIn('"vibe_coding"', self.source)

    def test_app_uses_unified_error_response_adapter(self):
        self.assertIn("from utils.error_contract import build_error_payload", self.source)
        self.assertIn("def error_response(", self.source)
        self.assertIn("build_error_payload(", self.source)

    def test_upload_tool_maps_openapi_import_error_to_unified_payload(self):
        self.assertIn("from tools.openapi_importer import OpenApiImportError", self.source)
        self.assertIn("except OpenApiImportError as exc", self.source)
        self.assertIn("details=exc.details", self.source)

    def test_task_submission_registers_timeout_watchdog(self):
        self.assertIn("task_timeout_seconds", self.source)
        self.assertIn("from threading import Timer", self.source)
        self.assertIn("Timer(task_timeout_seconds", self.source)
        self.assertIn("_mark_task_timeout_if_running", self.source)
        self.assertIn("taskManager.mark_task_timeout", self.source)

    def test_create_app_factory_exists_and_preserves_routes(self):
        self.assertIn("def create_app(settings=None, services=None):", self.source)
        routes = set()
        for node in ast.walk(self.module):
            if not isinstance(node, ast.FunctionDef):
                continue
            for decorator in node.decorator_list:
                if (
                    isinstance(decorator, ast.Call)
                    and isinstance(decorator.func, ast.Attribute)
                    and decorator.func.attr == "route"
                    and decorator.args
                    and isinstance(decorator.args[0], ast.Constant)
                ):
                    routes.add(decorator.args[0].value)

        for route in (
            "/",
            "/health",
            "/upload_tool",
            "/api_planning",
            "/api_task_status",
            "/clear_incomplete_tasks",
        ):
            self.assertIn(route, routes)

    def test_metrics_endpoint_exists(self):
        self.assertIn("@app.route('/metrics'", self.source)
        self.assertIn("text/plain", self.source)


if __name__ == "__main__":
    unittest.main()
