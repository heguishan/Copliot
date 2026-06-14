import unittest

from tasks.chat_task_helpers import build_context_messages, model_failure_message


class ChatTaskHelpersTest(unittest.TestCase):
    def test_build_context_messages_appends_current_query(self):
        contexts = [
            {"role": "user", "content": "上一轮问题"},
            {"role": "assistant", "content": "上一轮回答"},
        ]

        messages = build_context_messages(contexts, "这次的问题", 6)

        self.assertEqual(messages[-1], {"role": "user", "content": "这次的问题"})
        self.assertEqual(messages[0]["content"], "上一轮问题")

    def test_build_context_messages_avoids_duplicate_current_query(self):
        contexts = [{"role": "user", "content": "这次的问题"}]

        messages = build_context_messages(contexts, "这次的问题", 6)

        self.assertEqual(messages, [{"role": "user", "content": "这次的问题"}])

    def test_model_failure_message_is_user_visible(self):
        message = model_failure_message(RuntimeError("Access denied"))

        self.assertIn("模型调用失败", message)
        self.assertIn("Access denied", message)


if __name__ == "__main__":
    unittest.main()
