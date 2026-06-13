from typing import Dict, Iterable, List, Optional

from .models import SkillCandidate
from .query_rewriter import QueryRewriter
from .service import VibeToolRecommendationService


class PlanningOrchestrator:
    def __init__(
        self,
        local_provider=None,
        external_providers: Optional[Iterable] = None,
        query_rewriter: Optional[QueryRewriter] = None,
    ):
        self.local_provider = local_provider
        self.external_providers = list(external_providers or [])
        self.query_rewriter = query_rewriter or QueryRewriter()

    def plan(self, query: str, agents: Optional[List[str]] = None, limit: int = 5) -> Dict:
        target_agents = VibeToolRecommendationService._normalize_agents(agents)
        rewritten = self.query_rewriter.rewrite(query)
        plan_steps, selected = self._build_sub_question_plan(rewritten, target_agents, limit)
        candidate_options = [candidate for step in plan_steps for candidate in step.get("candidates", [])]
        requires_install = any(candidate.get("requires_install") for candidate in candidate_options)

        return self._result(
            rewritten=rewritten,
            candidates=selected,
            plan_steps=plan_steps,
            requires_install=requires_install,
            message="已按子问题生成待选择的 skill，请为每个子问题选择候选后再确认。" if selected else "本地和外部来源均未找到匹配 skill。",
        )

    def confirm(self, draft_plan: Dict, selections: List[Dict], agents: Optional[List[str]] = None) -> Dict:
        selected_by_step = {
            str(selection.get("step_id")): str(selection.get("candidate_id"))
            for selection in selections or []
        }
        confirmed_lines = []
        for step in draft_plan.get("plan", []):
            step_id = str(step.get("id") or "")
            candidate = self._selected_candidate(step, selected_by_step.get(step_id))
            if not candidate:
                continue
            confirmed_lines.append(self._confirmed_skill_text(candidate))
        return {
            "mode": "planning_confirmed",
            "executes_tools": False,
            "chat_response": "\n\n".join(confirmed_lines),
        }

    def _result(
        self,
        rewritten,
        candidates: List[SkillCandidate],
        plan_steps: List[Dict],
        requires_install: bool,
        message: str,
    ) -> Dict:
        return {
            "mode": "planning",
            "rewritten_query": rewritten.to_dict(),
            "intent": rewritten.intent or self._classify_intent(rewritten.rewritten_query),
            "plan": plan_steps,
            "tool_order": [candidate.to_dict() for candidate in candidates],
            "candidate_options": [candidate for step in plan_steps for candidate in step.get("candidates", [])],
            "install_commands": [],
            "sources": sorted({candidate.source for candidate in candidates}),
            "requires_install": requires_install,
            "selection_required": True,
            "message": message,
        }

    def _build_sub_question_plan(self, rewritten, agents: List[str], limit: int):
        sub_questions = self._sub_questions(rewritten)
        plan_steps = []
        selected_candidates: List[SkillCandidate] = []
        per_step_limit = 1 if rewritten.is_simple or len(sub_questions) <= 1 else limit

        for index, sub_question in enumerate(sub_questions):
            local_tools = VibeToolRecommendationService._filter_relevant_local(
                f"{rewritten.goal} {sub_question}",
                self._search_local(sub_question, limit),
            )
            external_tools = self._search_external(sub_question, limit)
            selected = VibeToolRecommendationService._dedupe(local_tools + external_tools)[:per_step_limit]
            selected_candidates.extend(selected)
            candidate_options = self._candidate_options(selected, agents)
            plan_steps.append({
                "id": f"sub-question-{index + 1}",
                "order": index + 1,
                "step": f"子问题 {index + 1}",
                "sub_question": sub_question,
                "description": sub_question,
                "tools": [candidate["name"] for candidate in candidate_options],
                "candidates": candidate_options,
            })

        return plan_steps, VibeToolRecommendationService._dedupe(selected_candidates)

    def _search_local(self, query: str, limit: int) -> List[SkillCandidate]:
        if not self.local_provider:
            return []
        try:
            return list(self.local_provider.search(query, limit=limit))
        except Exception:
            return []

    def _search_external(self, query: str, limit: int) -> List[SkillCandidate]:
        results: List[SkillCandidate] = []
        for provider in self.external_providers:
            try:
                results.extend(provider.search(query, limit=limit))
            except Exception:
                continue
        return results

    @staticmethod
    def _classify_intent(query: str) -> Dict:
        text = (query or "").lower()
        if any(keyword in text for keyword in ["codex", "claude", "vibe", "skill", "插件", "工具"]):
            name = "tool_recommendation"
        elif any(keyword in text for keyword in ["论文", "文献", "rag", "检索", "paper"]):
            name = "literature_research"
        elif any(keyword in text for keyword in ["代码", "开发", "实现", "修复"]):
            name = "software_development"
        else:
            name = "general_planning"
        return {
            "name": name,
            "confidence": 0.72,
            "reason": "基于用户查询关键词和当前选择的规划执行模式进行轻量识别。",
        }

    @staticmethod
    def _sub_questions(rewritten) -> List[str]:
        candidates = getattr(rewritten, "sub_questions", None) or rewritten.steps or [rewritten.rewritten_query]
        cleaned = []
        for item in candidates:
            value = str(item or "").strip()
            if value and value not in cleaned:
                cleaned.append(value)
        return cleaned or [rewritten.rewritten_query]

    @staticmethod
    def _candidate_options(candidates: List[SkillCandidate], agents: List[str]) -> List[Dict]:
        options = []
        for index, candidate in enumerate(candidates):
            candidate_dict = candidate.to_dict()
            requires_install = candidate.source != "local"
            candidate_dict.update({
                "id": f"candidate-{index + 1}",
                "requires_install": requires_install,
                "availability": "需要下载" if requires_install else "本地",
                "install_commands": VibeToolRecommendationService._install_commands([candidate], agents) if requires_install else [],
            })
            options.append(candidate_dict)
        return options

    @staticmethod
    def _selected_candidate(step: Dict, candidate_id: Optional[str]) -> Optional[Dict]:
        candidates = step.get("candidates") or []
        if not candidate_id:
            return None
        if candidate_id:
            for candidate in candidates:
                if str(candidate.get("id")) == candidate_id:
                    return candidate
        return None

    @staticmethod
    def _confirmed_skill_text(candidate: Dict) -> str:
        commands = [
            str(command.get("command"))
            for command in candidate.get("install_commands", [])
            if command.get("command")
        ]
        if commands:
            install_command = "\n".join(commands)
        elif candidate.get("source") == "local":
            install_command = "无需安装（本地 skill 已可用）"
        else:
            install_command = "无可用安装命令"
        local_skill_name = (
            candidate.get("skill_name")
            or str(candidate.get("package") or "").replace("local:", "", 1)
            or candidate.get("name")
        )
        return "\n".join([
            f"名称：{candidate.get('name') or ''}",
            f"安装命令：{install_command}",
            f"本地 skill 名称：{local_skill_name}",
        ])
