from typing import Iterable, List, Optional

from .orchestrator import PlanningOrchestrator


class VibeModeRouter:
    def __init__(
        self,
        simple_handler,
        local_provider=None,
        external_providers: Optional[Iterable] = None,
        planning_orchestrator: Optional[PlanningOrchestrator] = None,
    ):
        self.simple_handler = simple_handler
        self.local_provider = local_provider
        self.external_providers = list(external_providers or [])
        self.planning_orchestrator = planning_orchestrator or PlanningOrchestrator(
            local_provider=local_provider,
            external_providers=self.external_providers,
        )

    def run(
        self,
        mode: str,
        query: str,
        contexts,
        context_number: int,
        agents: Optional[List[str]] = None,
        limit: int = 5,
    ):
        normalized = normalize_mode(mode)
        if normalized == "simple":
            return self.simple_handler(query, contexts, context_number)
        if normalized == "planning":
            return self.planning_orchestrator.plan(query, agents=agents, limit=limit)
        return self.simple_handler(query, contexts, context_number)

    def confirm_plan(self, draft_plan, selections, agents: Optional[List[str]] = None):
        return self.planning_orchestrator.confirm(draft_plan, selections, agents=agents)


def normalize_mode(mode: str) -> str:
    value = str(mode or "").strip().lower()
    aliases = {
        "": "simple",
        "chat": "simple",
        "simple": "simple",
        "local": "simple",
        "copilot": "planning",
        "plan": "planning",
        "planning": "planning",
    }
    return aliases.get(value, "simple")
