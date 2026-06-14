import unittest
from pathlib import Path


class FrontendContractsTest(unittest.TestCase):
    def test_index_exposes_task_cleanup_and_plan_confirmation_controls(self):
        html = Path("static/index.html").read_text(encoding="utf-8")

        self.assertIn('id="clearTasksBtn"', html)
        self.assertIn('id="planSelectionPanel"', html)
        self.assertIn('id="confirmPlanBtn"', html)
        self.assertIn('id="simpleModeBtn"', html)
        self.assertIn('id="planningModeBtn"', html)
        self.assertNotIn('id="vibeModeBtn"', html)
        self.assertNotIn("Vibe Coding", html)
        self.assertNotIn('value="demo"', html)
        self.assertNotIn('value="123456"', html)

    def test_app_calls_task_cleanup_and_plan_confirmation_endpoints(self):
        script = Path("static/app.js").read_text(encoding="utf-8")

        self.assertIn('"/clear_incomplete_tasks"', script)
        self.assertIn('"/api_planning/confirm"', script)
        self.assertIn("renderPlanSelection", script)

    def test_plan_confirmation_prefers_compact_chat_response(self):
        script = Path("static/app.js").read_text(encoding="utf-8")

        self.assertIn("result.chat_response || JSON.stringify(result, null, 2)", script)

    def test_plan_selection_labels_sub_questions(self):
        script = Path("static/app.js").read_text(encoding="utf-8")

        self.assertIn("step.sub_question || step.step", script)

    def test_frontend_exposes_only_simple_and_planning_modes(self):
        script = Path("static/app.js").read_text(encoding="utf-8")

        self.assertIn('setMode("simple")', script)
        self.assertIn('setMode("planning")', script)
        self.assertNotIn("vibeModeBtn", script)
        self.assertNotIn("vibe_coding", script)

    def test_frontend_uses_single_api_error_formatter(self):
        script = Path("static/app.js").read_text(encoding="utf-8")

        self.assertIn("function formatApiError(error)", script)
        self.assertIn("const formatted = formatApiError(error);", script)
        self.assertNotIn("error.data || error.message", script)


if __name__ == "__main__":
    unittest.main()
