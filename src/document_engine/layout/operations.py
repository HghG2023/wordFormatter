from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class RenderOperation:
    operation: str
    source_refs: List[str] = field(default_factory=list)
    value: Any = None
    node_id: str | None = None
    status: str = "planned"
    message: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

