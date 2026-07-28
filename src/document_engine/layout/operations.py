from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class RenderOperation:
    operation: str
    source_refs: List[Any] = field(default_factory=list)
    value: Any = None
    node_id: str | None = None
    operation_id: str = ""
    source_id: str = ""
    critical: bool = True
    preconditions: Dict[str, Any] = field(default_factory=dict)
    status: str = "planned"
    message: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)
    domain: str = "base"
    handler: str = ""
    anchor: str = "inside"
    text_span: Dict[str, int] | None = None
    depends_on: List[str] = field(default_factory=list)
    expected_effects: Dict[str, Any] = field(default_factory=dict)
    idempotency_key: str = ""
    rollback_group: str = ""
    origin_intent_id: str = ""
    precondition_fingerprint: str = ""
    schema_version: str = "render-operation-v2"

    def to_dict(self) -> Dict[str, Any]:
        from document_engine.contracts.source_reference import source_ref_to_dict

        data = asdict(self)
        data["source_refs"] = [source_ref_to_dict(ref) for ref in self.source_refs]
        return data

