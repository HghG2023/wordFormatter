from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping

from document_engine.contracts.source_reference import parse_source_ref, source_ref_to_dict


@dataclass
class DocumentNode:
    """Semantic tree node with source provenance and no template style knowledge."""

    node_id: str
    node_type: str
    semantic_role: str = ""
    parent_id: str | None = None
    children: List[str] = field(default_factory=list)
    source_refs: List[Any] = field(default_factory=list)
    text: str = ""
    confidence: float = 1.0
    provenance: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "node_id": self.node_id,
            "node_type": self.node_type,
            "semantic_role": self.semantic_role,
            "parent_id": self.parent_id,
            "children": list(self.children),
            "source_refs": [source_ref_to_dict(ref) for ref in self.source_refs],
            "text": self.text,
            "confidence": self.confidence,
            "provenance": self.provenance,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "DocumentNode":
        payload = dict(data)
        payload["source_refs"] = [parse_source_ref(ref) for ref in payload.get("source_refs", [])]
        return cls(**payload)


@dataclass
class DocumentTree:
    """Versioned semantic structure independent from Word template styles."""

    version: str = "document-tree-v3"
    root_id: str = "document"
    nodes: Dict[str, DocumentNode] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)
    audit_log: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "root_id": self.root_id,
            "nodes": {key: node.to_dict() for key, node in self.nodes.items()},
            "metadata": self.metadata,
            "audit_log": self.audit_log,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "DocumentTree":
        nodes = {key: DocumentNode.from_dict(value) for key, value in data.get("nodes", {}).items()}
        return cls(
            version=str(data.get("version", "document-tree-v3")),
            root_id=str(data.get("root_id", "document")),
            nodes=nodes,
            metadata=dict(data.get("metadata", {})),
            audit_log=[dict(item) for item in data.get("audit_log", [])],
        )

    def add_node(self, node: DocumentNode, parent_id: str | None) -> None:
        if node.node_id in self.nodes:
            raise ValueError(f"Duplicate node_id: {node.node_id}")
        node.parent_id = parent_id
        self.nodes[node.node_id] = node
        if parent_id:
            if parent_id not in self.nodes:
                raise ValueError(f"Parent node does not exist: {parent_id}")
            self.nodes[parent_id].children.append(node.node_id)
