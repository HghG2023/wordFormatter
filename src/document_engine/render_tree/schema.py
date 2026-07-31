from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping

from document_engine.contracts.source_reference import parse_source_ref, source_ref_to_dict
from document_engine.layout.operations import RenderOperation


@dataclass
class RenderNode:
    """One semantic node compiled into explicit, source-addressed operations."""

    node_id: str
    node_type: str
    semantic_role: str = ""
    source_refs: List[Any] = field(default_factory=list)
    content: Dict[str, Any] = field(default_factory=dict)
    render: Dict[str, Any] = field(default_factory=dict)
    layout: Dict[str, Any] = field(default_factory=dict)
    operations: List[RenderOperation] = field(default_factory=list)
    children: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "node_id": self.node_id,
            "node_type": self.node_type,
            "semantic_role": self.semantic_role,
            "source_refs": [source_ref_to_dict(ref) for ref in self.source_refs],
            "content": self.content,
            "render": self.render,
            "layout": self.layout,
            "operations": [operation.to_dict() for operation in self.operations],
            "children": list(self.children),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "RenderNode":
        payload = dict(data)
        payload["source_refs"] = [parse_source_ref(ref) for ref in payload.get("source_refs", [])]
        payload["operations"] = [RenderOperation(**operation) for operation in payload.get("operations", [])]
        return cls(**payload)


@dataclass
class RenderTree:
    """Validated execution plan; no renderer is allowed to infer missing styles."""

    version: str = "render-tree-v4"
    root_id: str = "document"
    nodes: Dict[str, RenderNode] = field(default_factory=dict)
    template_profile: Dict[str, Any] = field(default_factory=dict)
    style_bindings: Dict[str, Any] = field(default_factory=dict)
    config: Dict[str, Any] = field(default_factory=dict)
    numbering: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    caption_library: List[Dict[str, str]] = field(default_factory=list)
    references: List[Dict[str, Any]] = field(default_factory=list)
    audit_log: List[Dict[str, Any]] = field(default_factory=list)
    refinement: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "root_id": self.root_id,
            "nodes": {key: node.to_dict() for key, node in self.nodes.items()},
            "template_profile": self.template_profile,
            "style_bindings": self.style_bindings,
            "config": self.config,
            "numbering": self.numbering,
            "caption_library": self.caption_library,
            "references": self.references,
            "audit_log": self.audit_log,
            "refinement": self.refinement,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "RenderTree":
        return cls(
            version=str(data.get("version", "render-tree-v3")),
            root_id=str(data.get("root_id", "document")),
            nodes={key: RenderNode.from_dict(value) for key, value in data.get("nodes", {}).items()},
            template_profile=dict(data.get("template_profile", {})),
            style_bindings=dict(data.get("style_bindings", {})),
            config=dict(data.get("config", {})),
            numbering=dict(data.get("numbering", {})),
            caption_library=[dict(item) for item in data.get("caption_library", [])],
            references=[dict(item) for item in data.get("references", [])],
            audit_log=[dict(item) for item in data.get("audit_log", [])],
            refinement=dict(data.get("refinement", {})),
        )
