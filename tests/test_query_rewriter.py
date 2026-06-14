import json
import unittest

from vibe_recommendation.query_rewriter import QueryRewriter


class FakeLocalApi:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def chat_completions(self, prompt, model, temperature, top_p):
        self.calls.append({
            "prompt": prompt,
            "model": model,
            "temperature": temperature,
            "top_p": top_p,
        })
        return json.dumps(self.payload, ensure_ascii=False)


class QueryRewriterTest(unittest.TestCase):
    def test_rewrite_uses_local_api_for_intent_and_sub_questions(self):
        api = FakeLocalApi({
            "rewritten_query": "搭建 RAG 知识库并支持资料检索",
            "intent": {
                "name": "knowledge_base",
                "confidence": 0.91,
                "reason": "用户需要知识库构建和检索能力",
            },
            "sub_questions": ["搭建 RAG 知识库", "检索知识库资料"],
            "is_simple": False,
        })
        rewriter = QueryRewriter(
            local_api=api,
            model_name="local-intent-model",
            temperature=0.2,
            top_p=0.7,
        )

        result = rewriter.rewrite("我想做一个知识库，然后查询资料")

        self.assertEqual(result.rewritten_query, "搭建 RAG 知识库并支持资料检索")
        self.assertEqual(result.intent["name"], "knowledge_base")
        self.assertEqual(result.sub_questions, ["搭建 RAG 知识库", "检索知识库资料"])
        self.assertFalse(result.is_simple)
        self.assertEqual(result.steps, ["搭建 RAG 知识库", "检索知识库资料"])
        self.assertEqual(api.calls[0]["model"], "local-intent-model")
        self.assertIn("JSON", api.calls[0]["prompt"])

    def test_rewrite_falls_back_to_rules_when_local_api_returns_invalid_json(self):
        api = FakeLocalApi("not-json")
        rewriter = QueryRewriter(local_api=api, model_name="local-intent-model")

        result = rewriter.rewrite("检索论文，然后生成摘要")

        self.assertEqual(result.sub_questions, ["检索论文", "生成摘要"])
        self.assertEqual(result.intent["name"], "literature_research")
        self.assertFalse(result.is_simple)


if __name__ == "__main__":
    unittest.main()
