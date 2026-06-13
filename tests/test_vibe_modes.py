import unittest

from vibe_recommendation.mode_router import VibeModeRouter, normalize_mode
from vibe_recommendation.models import SkillCandidate
from vibe_recommendation.models import RewrittenQuery
from vibe_recommendation.orchestrator import PlanningOrchestrator


class FakeSimpleHandler:
    def __init__(self):
        self.calls = []

    def __call__(self, query, contexts, context_number):
        self.calls.append((query, contexts, context_number))
        return {"mode": "simple", "systemOutput": f"simple:{query}"}


class FakeExternalProvider:
    def __init__(self, candidates):
        self.candidates = candidates
        self.called = False

    def search(self, query, limit=5):
        self.called = True
        return self.candidates


class FakeLocalProvider:
    def __init__(self, candidates):
        self.candidates = candidates
        self.called = False

    def search(self, query, limit=5):
        self.called = True
        return self.candidates


class QueryAwareProvider:
    def __init__(self, mapping):
        self.mapping = mapping
        self.calls = []

    def search(self, query, limit=5):
        self.calls.append(query)
        for key, candidates in self.mapping.items():
            if key in query:
                return candidates[:limit]
        return []


class FakeRewriter:
    def __init__(self, rewritten):
        self.rewritten = rewritten

    def rewrite(self, query):
        return self.rewritten


class VibeModeRouterTest(unittest.TestCase):
    def test_simple_mode_uses_simple_handler_without_external_lookup(self):
        external = FakeExternalProvider([
            SkillCandidate(
                name="external",
                description="external",
                source="skills.sh",
                package="owner/repo",
            )
        ])
        simple = FakeSimpleHandler()
        router = VibeModeRouter(
            simple_handler=simple,
            local_provider=FakeLocalProvider([]),
            external_providers=[external],
        )

        result = router.run("simple", "你好", [], 6, ["codex"])

        self.assertEqual(result["mode"], "simple")
        self.assertEqual(result["systemOutput"], "simple:你好")
        self.assertFalse(external.called)

    def test_planning_mode_returns_plan_and_local_tools(self):
        local_tool = SkillCandidate(
            name="综合检索论文",
            description="本地论文检索工具",
            source="local",
            package="local:searchPapers",
            skill_name="searchPapers",
        )
        external = FakeExternalProvider([])
        router = VibeModeRouter(
            simple_handler=FakeSimpleHandler(),
            local_provider=FakeLocalProvider([local_tool]),
            external_providers=[external],
        )

        result = router.run("planning", "检索 RAG 评估论文", [], 6, ["codex"])

        self.assertEqual(result["mode"], "planning")
        self.assertTrue(result["plan"])
        self.assertEqual(result["tool_order"][0]["source"], "local")
        self.assertEqual(result["install_commands"], [])
        self.assertFalse(result["requires_install"])
        self.assertTrue(external.called)

    def test_planning_mode_returns_selectable_candidates_per_sub_question(self):
        paper_tool = SkillCandidate(
            name="论文检索",
            description="检索论文和文献",
            source="local",
            package="local:paper-search",
            skill_name="paper-search",
        )
        chart_skill = SkillCandidate(
            name="chart-builder",
            description="Build charts for reports",
            source="skills.sh",
            package="owner/chart-skills",
            skill_name="chart-builder",
        )
        rewritten = RewrittenQuery(
            original_query="检索 RAG 论文并生成可视化图表",
            rewritten_query="检索 RAG 论文；生成可视化图表",
            goal="完成论文检索和图表生成",
            steps=["检索 RAG 论文", "生成可视化图表"],
            intent={"name": "literature_report", "confidence": 0.9, "reason": "需要两个独立能力"},
            sub_questions=["检索 RAG 论文", "生成可视化图表"],
            is_simple=False,
        )
        orchestrator = PlanningOrchestrator(
            local_provider=QueryAwareProvider({"论文": [paper_tool]}),
            external_providers=[QueryAwareProvider({"图表": [chart_skill]})],
            query_rewriter=FakeRewriter(rewritten),
        )
        router = VibeModeRouter(
            simple_handler=FakeSimpleHandler(),
            planning_orchestrator=orchestrator,
        )

        result = router.run("planning", "检索 RAG 论文并生成可视化图表", [], 6, ["codex"])

        self.assertTrue(result["selection_required"])
        self.assertEqual([step["sub_question"] for step in result["plan"]], ["检索 RAG 论文", "生成可视化图表"])
        self.assertEqual([candidate["name"] for candidate in result["plan"][0]["candidates"]], ["论文检索"])
        self.assertEqual([candidate["name"] for candidate in result["plan"][1]["candidates"]], ["chart-builder"])

    def test_planning_mode_returns_one_candidate_for_simple_question(self):
        spreadsheet_skill = SkillCandidate(
            name="spreadsheet-cleaner",
            description="Clean spreadsheet data",
            source="skills.sh",
            package="owner/sheet-skills",
            skill_name="spreadsheet-cleaner",
        )
        broad_skill = SkillCandidate(
            name="spreadsheet-suite",
            description="Broad spreadsheet automation suite",
            source="skills.sh",
            package="owner/sheet-suite",
            skill_name="spreadsheet-suite",
        )
        rewritten = RewrittenQuery(
            original_query="清洗 Excel 表格",
            rewritten_query="清洗 Excel 表格",
            goal="清洗 Excel 表格",
            steps=["清洗 Excel 表格"],
            intent={"name": "spreadsheet_cleanup", "confidence": 0.94, "reason": "单一表格清洗任务"},
            sub_questions=["清洗 Excel 表格"],
            is_simple=True,
        )
        orchestrator = PlanningOrchestrator(
            external_providers=[QueryAwareProvider({"Excel": [spreadsheet_skill, broad_skill]})],
            query_rewriter=FakeRewriter(rewritten),
        )
        router = VibeModeRouter(simple_handler=FakeSimpleHandler(), planning_orchestrator=orchestrator)

        result = router.run("planning", "清洗 Excel 表格", [], 6, ["codex"])

        self.assertEqual(len(result["plan"]), 1)
        self.assertEqual(result["plan"][0]["sub_question"], "清洗 Excel 表格")
        self.assertEqual([candidate["name"] for candidate in result["plan"][0]["candidates"]], ["spreadsheet-cleaner"])

    def test_confirm_plan_returns_compact_chat_response_without_redundant_plan(self):
        external_skill = SkillCandidate(
            name="knowledge-base-builder",
            description="Build and manage a RAG knowledge base",
            source="skills.sh",
            package="owner/knowledge-base-skills",
            skill_name="knowledge-base-builder",
        )
        rewritten = RewrittenQuery(
            original_query="我想做一个知识库",
            rewritten_query="构建知识库",
            goal="构建知识库",
            steps=["构建知识库"],
            intent={"name": "knowledge_base", "confidence": 0.9, "reason": "单一知识库任务"},
            sub_questions=["构建知识库"],
            is_simple=True,
        )
        orchestrator = PlanningOrchestrator(
            external_providers=[FakeExternalProvider([external_skill])],
            query_rewriter=FakeRewriter(rewritten),
        )
        router = VibeModeRouter(
            simple_handler=FakeSimpleHandler(),
            planning_orchestrator=orchestrator,
        )
        draft = router.run("planning", "我想做一个知识库", [], 6, ["codex"])
        step = draft["plan"][0]
        external_candidate = step["candidates"][0]

        result = router.confirm_plan(
            draft,
            [{"step_id": step["id"], "candidate_id": external_candidate["id"]}],
            agents=["codex"],
        )

        self.assertEqual(result["mode"], "planning_confirmed")
        self.assertFalse(result["executes_tools"])
        self.assertNotIn("final_plan", result)
        self.assertNotIn("install_commands", result)
        self.assertIn("名称：knowledge-base-builder", result["chat_response"])
        self.assertIn("安装命令：npx skills add owner/knowledge-base-skills --skill knowledge-base-builder -a codex -y", result["chat_response"])
        self.assertIn("本地 skill 名称：knowledge-base-builder", result["chat_response"])

    def test_planning_mode_filters_unrelated_local_tools_before_external_fallback(self):
        local_tool = SkillCandidate(
            name="文献检索",
            description="根据 DOI、标题和作者检索论文文献",
            source="local",
            package="local:literature-search",
            skill_name="literature-search",
        )
        external_skill = SkillCandidate(
            name="knowledge-base-builder",
            description="Build and manage a RAG knowledge base for agent projects",
            source="skills.sh",
            package="owner/knowledge-base-skills",
            skill_name="knowledge-base-builder",
        )
        external = FakeExternalProvider([external_skill])
        router = VibeModeRouter(
            simple_handler=FakeSimpleHandler(),
            local_provider=FakeLocalProvider([local_tool]),
            external_providers=[external],
        )

        result = router.run("planning", "我想做一个知识库", [], 6, ["codex"])

        self.assertEqual(result["mode"], "planning")
        self.assertTrue(external.called)
        self.assertEqual(result["tool_order"][0]["source"], "skills.sh")
        self.assertTrue(result["requires_install"])

    def test_vibe_coding_mode_is_no_longer_supported_and_falls_back_to_simple(self):
        external = FakeExternalProvider([
            SkillCandidate(
                name="frontend-design",
                description="Frontend workflow",
                source="skills.sh",
                package="vercel-labs/agent-skills",
                skill_name="frontend-design",
            )
        ])
        simple = FakeSimpleHandler()
        router = VibeModeRouter(
            simple_handler=simple,
            local_provider=FakeLocalProvider([]),
            external_providers=[external],
        )

        result = router.run("vibe_coding", "推荐前端开发技能", [], 6, ["codex"])

        self.assertEqual(normalize_mode("vibe_coding"), "simple")
        self.assertEqual(result["mode"], "simple")
        self.assertEqual(result["systemOutput"], "simple:推荐前端开发技能")
        self.assertFalse(external.called)


if __name__ == "__main__":
    unittest.main()
