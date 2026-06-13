import unittest
from unittest.mock import patch

from tasks.task_manager import TaskManager


class FakeTask:
    def __init__(self, task_id, status):
        self.task_id = task_id
        self.status = status
        self.nodes = [{"id": "old"}]
        self.edges = [{"from": "old"}]
        self.isSuccess = ""
        self.systemOutput = "running"
        self.error = {}
        self.saved = False

    def save(self):
        self.saved = True


class TaskManagerClearTest(unittest.TestCase):
    def test_clear_incomplete_tasks_marks_open_tasks_as_cleared(self):
        open_tasks = [
            FakeTask("task-1", 0),
            FakeTask("task-2", 3),
        ]

        class FakeTaskModel:
            @staticmethod
            def objects(**filters):
                self.assertEqual(filters, {"status__ne": -1})
                return open_tasks

        manager = TaskManager.__new__(TaskManager)

        with patch("tasks.task_manager.Task", FakeTaskModel):
            result = manager.clear_incomplete_tasks()

        self.assertEqual(result["cleared"], 2)
        self.assertEqual(result["task_ids"], ["task-1", "task-2"])
        for task in open_tasks:
            self.assertEqual(task.status, -1)
            self.assertEqual(task.nodes, [])
            self.assertEqual(task.edges, [])
            self.assertEqual(task.error["code"], "TASK_CLEARED")
            self.assertEqual(task.error["details"], {"task_id": task.task_id})
            self.assertTrue(task.saved)

    def test_update_task_persists_structured_error(self):
        task = FakeTask("task-1", 0)

        class FakeTaskQuery:
            @staticmethod
            def get(task_id):
                self.assertEqual(task_id, "task-1")
                return task

        class FakeTaskModel:
            objects = FakeTaskQuery()

        manager = TaskManager.__new__(TaskManager)
        error = {
            "code": "MODEL_CALL_FAILED",
            "message": "model failed",
            "request_id": "req-1",
            "details": {"mode": "planning"},
        }

        with patch("tasks.task_manager.Task", FakeTaskModel):
            result = manager.update_task(
                "task-1",
                [],
                [],
                "model failed",
                "task failed",
                True,
                error=error,
            )

        self.assertEqual(result, "task-1")
        self.assertEqual(task.error, error)
        self.assertTrue(task.saved)

    def test_update_task_does_not_overwrite_terminal_task(self):
        task = FakeTask("task-1", -1)
        task.systemOutput = "already done"

        class FakeTaskQuery:
            @staticmethod
            def get(task_id):
                self.assertEqual(task_id, "task-1")
                return task

        class FakeTaskModel:
            objects = FakeTaskQuery()

        manager = TaskManager.__new__(TaskManager)

        with patch("tasks.task_manager.Task", FakeTaskModel):
            result = manager.update_task(
                "task-1",
                [{"id": "new"}],
                [],
                "overwritten",
                "task failed",
                True,
            )

        self.assertIsNone(result)
        self.assertEqual(task.systemOutput, "already done")
        self.assertFalse(task.saved)

    def test_mark_task_timeout_sets_terminal_structured_error(self):
        task = FakeTask("task-1", 0)

        class FakeTaskQuery:
            @staticmethod
            def get(task_id):
                self.assertEqual(task_id, "task-1")
                return task

        class FakeTaskModel:
            objects = FakeTaskQuery()

        manager = TaskManager.__new__(TaskManager)

        with patch("tasks.task_manager.Task", FakeTaskModel):
            result = manager.mark_task_timeout("task-1", timeout_seconds=30)

        self.assertEqual(result, "task-1")
        self.assertEqual(task.status, -1)
        self.assertEqual(task.error["code"], "TASK_TIMEOUT")
        self.assertEqual(task.error["details"], {"task_id": "task-1", "timeout_seconds": 30})
        self.assertTrue(task.saved)


if __name__ == "__main__":
    unittest.main()
