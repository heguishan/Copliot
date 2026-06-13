import unittest
from unittest.mock import patch

from models import llm as llm_module
from models.llm import LargeLanguageModel


class BrokenCompletions:
    def __init__(self):
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        raise RuntimeError("Access denied")


class BrokenChat:
    def __init__(self):
        self.completions = BrokenCompletions()


class BrokenClient:
    def __init__(self):
        self.chat = BrokenChat()


class LargeLanguageModelFailureTest(unittest.TestCase):
    def test_context_chat_completions_raises_after_final_retry(self):
        llm = LargeLanguageModel.__new__(LargeLanguageModel)
        llm.openai_client = BrokenClient()
        llm.retries = 2
        llm.backoff = lambda wait=None: None

        with patch.object(llm_module.logger, "error"):
            with self.assertRaisesRegex(RuntimeError, "Access denied"):
                llm.context_chat_completions(
                    [{"role": "user", "content": "你好"}],
                    "qwen-test",
                    0.01,
                    0.01,
                    6,
                )

        self.assertEqual(llm.openai_client.chat.completions.calls, 2)


if __name__ == "__main__":
    unittest.main()
