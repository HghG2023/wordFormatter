from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List

from document_engine.layout.operations import RenderOperation


@dataclass
class RenderNode:
    node_id: str
    node_type: str
    source_refs: List[str] = field(default_factory=list)
    content: Dict[str, Any] = field(default_factory=dict)
    render: Dict[str, Any] = field(default_factory=dict)
    layout: Dict[str, Any] = field(default_factory=dict)
    operations: List[RenderOperation] = field(default_factory=list)
    children: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["operations"] = [operation.to_dict() for operation in self.operations]
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RenderNode":
        payload = dict(data)
        payload["operations"] = [RenderOperation(**operation) for operation in payload.get("operations", [])]
        return cls(**payload)


@dataclass
class RenderTree:
    version: str = "render-tree-v2"
    root_id: str = "document"
    nodes: Dict[str, RenderNode] = field(default_factory=dict)
    template_profile: Dict[str, Any] = field(default_factory=dict)
    numbering: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    caption_library: List[Dict[str, str]] = field(default_factory=list)
    references: List[Dict[str, Any]] = field(default_factory=list)
    audit_log: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "root_id": self.root_id,
            "nodes": {key: node.to_dict() for key, node in self.nodes.items()},
            "template_profile": self.template_profile,
            "numbering": self.numbering,
            "caption_library": self.caption_library,
            "references": self.references,
            "audit_log": self.audit_log,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RenderTree":
        nodes = {key: RenderNode.from_dict(value) for key, value in data.get("nodes", {}).items()}
        return cls(
            version=data.get("version", "render-tree-v2"),
            root_id=data.get("root_id", "document"),
            nodes=nodes,
            template_profile=data.get("template_profile", {}),
            numbering=data.get("numbering", {}),
            caption_library=data.get("caption_library", []),
            references=data.get("references", []),
            audit_log=data.get("audit_log", []),
        )

