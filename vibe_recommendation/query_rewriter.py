import json
import re
from typing import Dict, List, Optional

from .models import RewrittenQuery


class QueryRewriter:
    def __init__(
        self,
        local_api=None,
        model_name: Optional[str] = None,
        temperature: float = 0.01,
        top_p: float = 0.01,
    ):
        self.local_api = local_api
        self.model_name = model_name
        self.temperature = temperature
        self.top_p = top_p

    def rewrite(self, query: str) -> RewrittenQuery:
        normalized = self._normalize(query)
        api_result = self._rewrite_with_local_api(query=query, normalized=normalized)
        if api_result:
            return api_result

        steps = self._extract_steps(normalized)
        goal = self._goal_from_query(normalized)
        sub_questions = steps or [goal]
        rewritten = "；".join(steps) if steps else goal
        return RewrittenQuery(
            original_query=query,
            rewritten_query=rewritten,
            goal=goal,
            steps=sub_questions,
            intent=self._classify_intent(normalized),
            sub_questions=sub_questions,
            is_simple=len(sub_questions) <= 1,
        )

    def _rewrite_with_local_api(self, query: str, normalized: str) -> Optional[RewrittenQuery]:
        if not self.local_api or not self.model_name:
            return None
        try:
            content = self.local_api.chat_completions(
                self._analysis_prompt(query),
                self.model_name,
                self.temperature,
                self.top_p,
            )
            payload = self._parse_json_object(content)
            if not payload:
                return None

            rewritten_query = str(payload.get("rewritten_query") or normalized).strip()
            goal = str(payload.get("goal") or rewritten_query or self._goal_from_query(normalized)).strip()
            sub_questions = self._clean_list(payload.get("sub_questions"))
            if not sub_questions:
                sub_questions = self._extract_steps(rewritten_query) or [goal]
            intent = payload.get("intent") if isinstance(payload.get("intent"), dict) else {}
            if not intent.get("name"):
                intent = self._classify_intent(f"{goal} {rewritten_query}")
            is_simple = bool(payload.get("is_simple")) or len(sub_questions) <= 1

            return RewrittenQuery(
                original_query=query,
                rewritten_query=rewritten_query,
                goal=goal,
                steps=sub_questions,
                intent=intent,
                sub_questions=sub_questions,
                is_simple=is_simple,
            )
        except Exception:
            return None

    @staticmethod
    def _analysis_prompt(query: str) -> str:
        return (
            "请调用本地模型完成用户问题改写、用户意图识别和子问题拆解。"
            "只返回 JSON，不要解释。JSON 字段必须包含："
            "rewritten_query 字符串，intent 对象(name, confidence, reason)，"
            "sub_questions 字符串数组，is_simple 布尔值。"
            f"\n用户问题：{query}"
        )

    @staticmethod
    def _parse_json_object(content) -> Optional[Dict]:
        if isinstance(content, dict):
            return content
        text = str(content or "").strip()
        if not text:
            return None
        fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.S)
        if fenced:
            text = fenced.group(1)
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            return None
        return parsed if isinstance(parsed, dict) else None

    @staticmethod
    def _clean_list(value) -> List[str]:
        if not isinstance(value, list):
            return []
        cleaned = []
        for item in value:
            text = str(item or "").strip(" \t\r\n。；;，,")
            if text and text not in cleaned:
                cleaned.append(text)
        return cleaned

    @staticmethod
    def _normalize(query: str) -> str:
        return re.sub(r"\s+", " ", (query or "").strip())

    @staticmethod
    def _goal_from_query(query: str) -> str:
        cleaned = query.strip(" 。.，,")
        return cleaned or "推荐可用于当前任务的工具"

    @staticmethod
    def _extract_steps(query: str) -> List[str]:
        if not query:
            return []
        parts = re.split(r"(?:，|,|；|;|\n|然后|再|并且|以及|最后|先)", query)
        steps = [part.strip(" 。.，,") for part in parts if part.strip(" 。.，,")]
        return steps if len(steps) > 1 else []

    @staticmethod
    def _default_steps() -> List[str]:
        return [
            "分析用户意图并重写查询",
            "检索本地工具库",
            "按需检索外部 Agent 技能",
            "生成工具使用顺序和安装命令",
        ]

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
            "reason": "基于用户问题关键词和规则回退逻辑识别。",
        }
