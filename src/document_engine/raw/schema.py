from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping

from document_engine.contracts.source_reference import (
    SourceReference,
    SourceReferenceLike,
    parse_source_ref,
    source_ref_to_dict,
)


RAW_DOCUMENT_SCHEMA_VERSION = "raw-document-v2"


@dataclass
class RawItem:
    """One source-ordered fact item; semantic classification is deliberately absent."""

    source_ref: SourceReferenceLike
    raw_type: str
    text: str = ""
    order_index: int = -1
    style_features: Dict[str, Any] = field(default_factory=dict)
    layout_features: Dict[str, Any] = field(default_factory=dict)
    content_features: Dict[str, Any] = field(default_factory=dict)
    relationships: List[Dict[str, Any]] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    content: Any = None
    # Historical fields remain readable during the compatibility window.
    style: Dict[str, Any] = field(default_factory=dict)
    position: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.style_features and self.style:
            self.style_features = dict(self.style)
        if not self.layout_features and self.position:
            self.layout_features = dict(self.position)
        if not self.style:
            self.style = self.style_features
        if not self.position:
            self.position = self.layout_features
        if self.order_index < 0:
            if isinstance(self.source_ref, SourceReference):
                self.order_index = self.source_ref.body_order
            else:
                self.order_index = int(self.position.get("body_order", self.position.get("index", -1)))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_ref": source_ref_to_dict(self.source_ref),
            "raw_type": self.raw_type,
            "text": self.text,
            "order_index": self.order_index,
            "style_features": self.style_features,
            "layout_features": self.layout_features,
            "content_features": self.content_features,
            "relationships": self.relationships,
            "metadata": self.metadata,
            "content": self.content,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "RawItem":
        payload = dict(data)
        payload["source_ref"] = parse_source_ref(payload.get("source_ref", ""))
        # v1 artifacts used style/position instead of split fact namespaces.
        if "style_features" not in payload:
            payload["style_features"] = dict(payload.get("style", {}))
        if "layout_features" not in payload:
            payload["layout_features"] = dict(payload.get("position", {}))
        allowed = {
            "source_ref",
            "raw_type",
            "text",
            "order_index",
            "style_features",
            "layout_features",
            "content_features",
            "relationships",
            "metadata",
            "content",
            "style",
            "position",
        }
        return cls(**{key: value for key, value in payload.items() if key in allowed})

    @property
    def source_id(self) -> str:
        if isinstance(self.source_ref, SourceReference):
            return self.source_ref.source_id
        if isinstance(self.source_ref, Mapping):
            return str(self.source_ref.get("source_id", ""))
        return str(self.source_ref)


ParagraphRaw = RawItem
TableRaw = RawItem
FigureContainerRaw = RawItem
UnknownRaw = RawItem
ImageRaw = RawItem
FormulaRaw = RawItem
HeaderRaw = RawItem
FooterRaw = RawItem
PageBreakRaw = RawItem
SectionBreakRaw = RawItem
BookmarkRaw = RawItem
FieldRaw = RawItem


@dataclass
class RawDocument:
    """Versioned source-fact layer extracted without semantic decisions."""

    version: str = RAW_DOCUMENT_SCHEMA_VERSION
    document_id: str = ""
    source_path: str = ""
    source_format: str = ""
    source_sha256: str = ""
    text_summary_hash: str = ""
    extractor_version: str = "docx-extractor-v2"
    items: List[RawItem] = field(default_factory=list)
    source_inventory: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)
    audit_log: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "document_id": self.document_id,
            "source_path": self.source_path,
            "source_format": self.source_format,
            "source_sha256": self.source_sha256,
            "text_summary_hash": self.text_summary_hash,
            "extractor_version": self.extractor_version,
            "items": [item.to_dict() for item in self.items],
            "source_inventory": self.source_inventory,
            "metadata": self.metadata,
            "audit_log": self.audit_log,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "RawDocument":
        payload = dict(data)
        payload["items"] = [RawItem.from_dict(item) for item in payload.get("items", [])]
        return cls(**payload)

    def by_type(self, raw_type: str) -> List[RawItem]:
        return [item for item in self.items if item.raw_type == raw_type]

    def item_by_source_id(self, source_id: str) -> RawItem | None:
        return next((item for item in self.items if item.source_id == source_id), None)
