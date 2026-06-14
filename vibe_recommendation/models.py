from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class SkillCandidate:
    name: str
    description: str
    source: str
    package: str
    skill_name: Optional[str] = None
    url: Optional[str] = None
    score: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        return {key: value for key, value in data.items() if value not in (None, "", [], {})}


@dataclass
class RewrittenQuery:
    original_query: str
    rewritten_query: str
    goal: str
    steps: List[str]
    intent: Dict[str, Any] = field(default_factory=dict)
    sub_questions: List[str] = field(default_factory=list)
    is_simple: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
