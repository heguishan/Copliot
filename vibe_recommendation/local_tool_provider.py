from typing import List

from .models import SkillCandidate


class LocalToolProvider:
    def __init__(self, tool_manager):
        self.tool_manager = tool_manager

    def search(self, query: str, limit: int = 5) -> List[SkillCandidate]:
        tools = self._search_with_rerank(query, limit)
        if not tools:
            tools = self._search_by_keyword(query, limit)
        return [self._candidate_from_tool(tool) for tool in tools[:limit]]

    def _search_with_rerank(self, query: str, limit: int):
        search = getattr(self.tool_manager, "search_tools_with_rerank", None)
        if not search:
            return []
        try:
            return search(query, top_k=max(limit * 4, 10), final_top_n=limit)
        except Exception:
            return []

    def _search_by_keyword(self, query: str, limit: int):
        reader = getattr(self.tool_manager, "get_raw_all_tools", None)
        if not reader:
            return []
        tokens = self._tokens(query)
        matched = []
        try:
            for tool in reader():
                text = " ".join([
                    str(getattr(tool, "operationId", "")),
                    str(getattr(tool, "name_for_human", "")),
                    str(getattr(tool, "name_for_model", "")),
                    str(getattr(tool, "description", "")),
                ]).lower()
                if not tokens or any(token in text for token in tokens):
                    matched.append(tool)
                if len(matched) >= limit:
                    break
        except Exception:
            return []
        return matched

    @staticmethod
    def _candidate_from_tool(tool) -> SkillCandidate:
        operation_id = str(getattr(tool, "operationId", "") or getattr(tool, "tool_id", ""))
        return SkillCandidate(
            name=str(getattr(tool, "name_for_human", "") or operation_id or "local-tool"),
            description=str(getattr(tool, "description", "") or ""),
            source="local",
            package=f"local:{operation_id or getattr(tool, 'tool_id', '')}",
            skill_name=operation_id or None,
            metadata={
                "tool_id": getattr(tool, "tool_id", None),
                "operationId": getattr(tool, "operationId", None),
                "method": getattr(tool, "method", None),
                "path": getattr(tool, "path", None),
            },
        )

    @staticmethod
    def _tokens(query: str) -> List[str]:
        text = (query or "").lower()
        tokens = [token for token in text.split() if len(token) > 1]
        cjk_chars = [char for char in text if "\u4e00" <= char <= "\u9fff"]
        tokens.extend(
            "".join(cjk_chars[index:index + 2])
            for index in range(max(len(cjk_chars) - 1, 0))
        )
        return list(dict.fromkeys(tokens))
