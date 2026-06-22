from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class RawItem:
    source_ref: str
    raw_type: str
    text: str = ""
    content: Any = None
    style: Dict[str, Any] = field(default_factory=dict)
    position: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RawItem":
        return cls(**data)


ParagraphRaw = RawItem
TableRaw = RawItem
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
    version: str = "raw-document-v1"
    source_path: str = ""
    source_format: str = ""
    items: List[RawItem] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    audit_log: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RawDocument":
        payload = dict(data)
        payload["items"] = [RawItem.from_dict(item) for item in payload.get("items", [])]
        return cls(**payload)

    def by_type(self, raw_type: str) -> List[RawItem]:
        return [item for item in self.items if item.raw_type == raw_type]

