from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class DocumentNode:
    node_id: str
    node_type: str
    parent_id: str | None = None
    children: List[str] = field(default_factory=list)
    source_refs: List[str] = field(default_factory=list)
    text: str = ""
    confidence: float = 1.0
    provenance: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DocumentNode":
        return cls(**data)


@dataclass
class DocumentTree:
    version: str = "document-tree-v2"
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
    def from_dict(cls, data: Dict[str, Any]) -> "DocumentTree":
        nodes = {key: DocumentNode.from_dict(value) for key, value in data.get("nodes", {}).items()}
        return cls(
            version=data.get("version", "document-tree-v2"),
            root_id=data.get("root_id", "document"),
            nodes=nodes,
            metadata=data.get("metadata", {}),
            audit_log=data.get("audit_log", []),
        )

    def add_node(self, node: DocumentNode, parent_id: str | None) -> None:
        node.parent_id = parent_id
        self.nodes[node.node_id] = node
        if parent_id and parent_id in self.nodes:
            self.nodes[parent_id].children.append(node.node_id)

