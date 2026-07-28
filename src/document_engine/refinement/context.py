from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict

from document_engine.raw.schema import RawDocument
from document_engine.tree.schema import DocumentTree

from .config import RefinementConfig
from .contracts import NativeWordInventory
from .object_identity import ObjectRegistry


@dataclass(frozen=True)
class RefinementContext:
    """Immutable plugin view; plugins can plan but cannot access a DOCX object."""

    raw_document: RawDocument
    document_tree: DocumentTree
    inventory: NativeWordInventory
    object_registry: ObjectRegistry
    config: RefinementConfig
    resolved_decisions: Dict[str, Any]
    source_sha256: str
    tree_hash: str
    template_hash: str
    config_hash: str
    template_version: str = ""
    source_path: str = ""
    rule_evidence: Dict[str, Any] = field(default_factory=dict)

    def node_for_source(self, source_id: str):
        return next(
            (
                node
                for node in self.document_tree.nodes.values()
                if source_id in {getattr(ref, "source_id", str(ref)) for ref in node.source_refs}
            ),
            None,
        )

    def raw_for_source(self, source_id: str):
        return self.raw_document.item_by_source_id(source_id)

    def paragraph_map(self, source_id: str):
        return next((item for item in self.inventory.paragraph_maps if item.source_id == source_id), None)

    def native_fields_for_part(self, part_name: str = "word/document.xml"):
        return [item for item in self.inventory.fields if item.part_name == part_name]
