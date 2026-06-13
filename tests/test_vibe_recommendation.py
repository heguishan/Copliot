import unittest

from vibe_recommendation.models import SkillCandidate
from vibe_recommendation.service import VibeToolRecommendationService


class FakeLocalProvider:
    def __init__(self, tools):
        self.tools = tools
        self.queries = []

    def search(self, query, limit=5):
        self.queries.append((query, limit))
        return self.tools


class FakeExternalProvider:
    def __init__(self, candidates):
        self.candidates = candidates
        self.called = False

    def search(self, query, limit=5):
        self.called = True
        return self.candidates


class VibeToolRecommendationServiceTest(unittest.TestCase):
    def test_local_tools_are_preferred_and_external_search_is_skipped(self):
        local_tool = SkillCandidate(
            name="本地文献检索",
            description="检索论文和文献",
            source="local",
            package="local:literature-search",
            skill_name="literature-search",
        )
        external_provider = FakeExternalProvider([
            SkillCandidate(
                name="external literature",
                description="external skill",
                source="skillsmp",
                package="owner/repo",
                skill_name="external-literature",
            )
        ])
        service = VibeToolRecommendationService(
            local_provider=FakeLocalProvider([local_tool]),
            external_providers=[external_provider],
        )

        result = service.recommend("帮我检索近三年 RAG 评估相关论文", agents=["codex", "claude-code"])

        self.assertFalse(external_provider.called)
        self.assertEqual(result["tool_order"][0]["source"], "local")
        self.assertEqual(result["tool_order"][0]["name"], "本地文献检索")
        self.assertEqual(result["install_commands"], [])
        self.assertIn("本地工具", result["message"])
        self.assertGreaterEqual(len(result["call_chain"]), 2)

    def test_external_fallback_generates_agent_specific_install_commands(self):
        candidate = SkillCandidate(
            name="frontend-design",
            description="Frontend design workflow",
            source="skills.sh",
            package="vercel-labs/agent-skills",
            skill_name="frontend-design",
            url="https://skills.sh/vercel-labs/agent-skills/frontend-design",
        )
        service = VibeToolRecommendationService(
            local_provider=FakeLocalProvider([]),
            external_providers=[FakeExternalProvider([candidate])],
        )

        result = service.recommend("为 Codex 推荐前端设计技能", agents=["codex", "claude-code"])

        commands = [item["command"] for item in result["install_commands"]]
        self.assertIn(
            "npx skills add vercel-labs/agent-skills --skill frontend-design -a codex -y",
            commands,
        )
        self.assertIn(
            "npx skills add vercel-labs/agent-skills --skill frontend-design -a claude-code -y",
            commands,
        )
        self.assertEqual(result["tool_order"][0]["source"], "skills.sh")
        self.assertIn("外部", result["message"])

    def test_search_query_keeps_user_goal_terms(self):
        local_provider = FakeLocalProvider([])
        service = VibeToolRecommendationService(
            local_provider=local_provider,
            external_providers=[FakeExternalProvider([])],
        )

        service.recommend("我想做一个知识库", agents=["codex"])

        self.assertIn("知识库", local_provider.queries[0][0])

    def test_unrelated_local_tools_do_not_block_external_fallback(self):
        local_tool = SkillCandidate(
            name="文献检索",
            description="根据 DOI、标题和作者检索论文文献",
            source="local",
            package="local:literature-search",
            skill_name="literature-search",
        )
        external_candidate = SkillCandidate(
            name="knowledge-base-builder",
            description="Build and manage a RAG knowledge base for agent projects",
            source="skills.sh",
            package="owner/knowledge-base-skills",
            skill_name="knowledge-base-builder",
        )
        external_provider = FakeExternalProvider([external_candidate])
        service = VibeToolRecommendationService(
            local_provider=FakeLocalProvider([local_tool]),
            external_providers=[external_provider],
        )

        result = service.recommend("我想做一个知识库", agents=["codex"])

        self.assertTrue(external_provider.called)
        self.assertEqual(result["tool_order"][0]["source"], "skills.sh")
        self.assertEqual(result["tool_order"][0]["name"], "knowledge-base-builder")
        self.assertTrue(result["install_commands"])

    def test_no_match_returns_clear_message(self):
        service = VibeToolRecommendationService(
            local_provider=FakeLocalProvider([]),
            external_providers=[FakeExternalProvider([])],
        )

        result = service.recommend("非常冷门且不可匹配的内部流程", agents=["codex"])

        self.assertEqual(result["tool_order"], [])
        self.assertEqual(result["install_commands"], [])
        self.assertIn("未找到", result["message"])


if __name__ == "__main__":
    unittest.main()
