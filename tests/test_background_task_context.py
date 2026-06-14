import ast
import unittest
from pathlib import Path


class BackgroundTaskContextTest(unittest.TestCase):
    def test_process_task_does_not_call_jsonify(self):
        source = Path("app.py").read_text(encoding="utf-8")
        module = ast.parse(source)
        process_task = next(
            node for node in module.body
            if isinstance(node, ast.FunctionDef) and node.name == "_process_task"
        )

        calls = [
            node for node in ast.walk(process_task)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "jsonify"
        ]

        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
