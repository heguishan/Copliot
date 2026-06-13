import re
from typing import Dict, Iterable, List, Optional, Set

from .models import SkillCandidate
from .query_rewriter import QueryRewriter


DEFAULT_AGENTS = ["codex", "claude-code"]


class VibeToolRecommendationService:
    def __init__(
        self,
        local_provider=None,
        external_providers: Optional[Iterable] = None,
        query_rewriter: Optional[QueryRewriter] = None,
    ):
        self.local_provider = local_provider
        self.external_providers = list(external_providers or [])
        self.query_rewriter = query_rewriter or QueryRewriter()

    def recommend(
        self,
        query: str,
        agents: Optional[List[str]] = None,
        limit: int = 5,
        prefer_local: bool = True,
    ) -> Dict:
        target_agents = self._normalize_agents(agents)
        rewritten = self.query_rewriter.rewrite(query)
        local_candidates = []
        if prefer_local:
            local_candidates = self._filter_relevant_local(
                f"{rewritten.goal} {rewritten.rewritten_query}",
                self._search_local(rewritten.rewritten_query, limit),
            )

        if local_candidates:
            selected = self._dedupe(local_candidates)[:limit]
            return self._build_result(
                rewritten=rewritten,
                candidates=selected,
                agents=target_agents,
                include_install_commands=False,
                local_lookup_enabled=prefer_local,
                message="已优先匹配本地工具，未触发外部技能搜索。",
            )

        external_candidates = self._search_external(rewritten.rewritten_query, limit)
        selected = self._dedupe(external_candidates)[:limit]
        if selected:
            return self._build_result(
                rewritten=rewritten,
                candidates=selected,
                agents=target_agents,
                include_install_commands=True,
                local_lookup_enabled=prefer_local,
                message="本地未找到匹配工具，已从外部 Agent 技能来源推荐候选工具。",
            )

        return {
            "rewritten_query": rewritten.to_dict(),
            "call_chain": self._call_chain(rewritten, [], local_lookup_enabled=prefer_local),
            "tool_order": [],
            "install_commands": [],
            "sources": [],
            "message": "未找到可匹配的本地工具或外部 Agent 技能。",
        }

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

    def _build_result(
        self,
        rewritten,
        candidates: List[SkillCandidate],
        agents: List[str],
        include_install_commands: bool,
        local_lookup_enabled: bool,
        message: str,
    ) -> Dict:
        return {
            "rewritten_query": rewritten.to_dict(),
            "call_chain": self._call_chain(rewritten, candidates, local_lookup_enabled=local_lookup_enabled),
            "tool_order": [candidate.to_dict() for candidate in candidates],
            "install_commands": self._install_commands(candidates, agents) if include_install_commands else [],
            "sources": sorted({candidate.source for candidate in candidates}),
            "message": message,
        }

    @staticmethod
    def _call_chain(rewritten, candidates: List[SkillCandidate], local_lookup_enabled: bool = True) -> List[Dict]:
        chain = [
            {
                "order": 1,
                "name": "rewrite_query",
                "description": "重写用户查询并拆解目标步骤",
                "input": rewritten.original_query,
                "output": rewritten.rewritten_query,
            }
        ]
        if local_lookup_enabled:
            chain.append({
                "order": 2,
                "name": "search_local_tools",
                "description": "优先检索本地工具库",
            })
        else:
            chain.append({
                "order": 2,
                "name": "skip_local_tools",
                "description": "直接检索外部 Agent 技能，避免被本地业务 API 拦截",
            })
        if candidates and candidates[0].source == "local":
            chain.append({
                "order": 3,
                "name": "use_local_tools",
                "description": "按推荐顺序使用本地工具",
                "tools": [candidate.name for candidate in candidates],
            })
        else:
            chain.extend([
                {
                    "order": 3,
                    "name": "search_external_skills",
                    "description": "本地无匹配时检索 skills.sh、SkillsMP 和 GitHub",
                },
                {
                    "order": 4,
                    "name": "install_recommended_skills",
                    "description": "为 Codex、Claude Code 等环境生成安装命令",
                    "tools": [candidate.name for candidate in candidates],
                },
            ])
        return chain

    @staticmethod
    def _install_commands(candidates: List[SkillCandidate], agents: List[str]) -> List[Dict]:
        commands = []
        for candidate in candidates:
            package = candidate.package or candidate.url
            if not package:
                continue
            for agent in agents:
                command = f"npx skills add {package}"
                if candidate.skill_name:
                    command += f" --skill {candidate.skill_name}"
                command += f" -a {agent} -y"
                commands.append({
                    "agent": agent,
                    "tool": candidate.name,
                    "source": candidate.source,
                    "command": command,
                })
        return commands

    @staticmethod
    def _normalize_agents(agents: Optional[List[str]]) -> List[str]:
        values = agents or DEFAULT_AGENTS
        normalized = []
        for agent in values:
            item = str(agent).strip().lower()
            if item and item not in normalized:
                normalized.append(item)
        return normalized or DEFAULT_AGENTS

    @staticmethod
    def _dedupe(candidates: List[SkillCandidate]) -> List[SkillCandidate]:
        seen = set()
        deduped = []
        for candidate in candidates:
            key = (candidate.source, candidate.package, candidate.skill_name or candidate.name)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(candidate)
        return deduped

    @classmethod
    def _filter_relevant_local(cls, query: str, candidates: List[SkillCandidate]) -> List[SkillCandidate]:
        query_terms = cls._meaningful_terms(query)
        if not query_terms:
            return candidates
        return [
            candidate
            for candidate in candidates
            if candidate.source != "local" or cls._is_candidate_relevant(query_terms, candidate)
        ]

    @classmethod
    def _is_candidate_relevant(cls, query_terms: Set[str], candidate: SkillCandidate) -> bool:
        candidate_terms = cls._meaningful_terms(cls._candidate_text(candidate))
        return bool(query_terms.intersection(candidate_terms))

    @staticmethod
    def _candidate_text(candidate: SkillCandidate) -> str:
        metadata_values = " ".join(str(value) for value in candidate.metadata.values())
        return " ".join([
            candidate.name,
            candidate.description,
            candidate.package,
            candidate.skill_name or "",
            candidate.url or "",
            metadata_values,
        ])

    @staticmethod
    def _meaningful_terms(text: str) -> Set[str]:
        normalized = str(text or "").lower()
        generic_terms = {
            "agent", "agents", "build", "coding", "codex", "create", "current",
            "make", "recommend", "skill", "skills", "task", "tool", "tools",
            "use", "using", "vibe", "want", "with",
            "一个", "以及", "任务", "使用", "分析", "创建", "当前", "意图",
            "技能", "推荐", "搜索", "查询", "构建", "检索", "生成", "用户",
            "用于", "目标", "安装", "工具", "帮我", "并且", "当前", "想做",
            "我们", "我想", "执行", "按需", "排序", "本地", "外部", "重写",
            "顺序", "命令",
        }

        terms = {
            token
            for token in re.findall(r"[a-z0-9]{3,}", normalized)
            if token not in generic_terms
        }
        for chunk in re.findall(r"[\u4e00-\u9fff]+", normalized):
            for size in (2, 3):
                terms.update(
                    chunk[index:index + size]
                    for index in range(len(chunk) - size + 1)
                    if chunk[index:index + size] not in generic_terms
                )
            if 2 <= len(chunk) <= 4 and chunk not in generic_terms:
                terms.add(chunk)
        return terms
