from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class DocumentNode:
    id: str
    type: str
    source_refs: List[str] = field(default_factory=list)
    text: str = ""
    level: Optional[int] = None
    style_id: Optional[str] = None
    numbering_id: Optional[str] = None
    confidence: Optional[float] = None
    attrs: Dict[str, Any] = field(default_factory=dict)
    children: List["DocumentNode"] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SectionNode:
    id: str
    type: str = "section"
    page_setup: Dict[str, Any] = field(default_factory=dict)
    header: Optional[DocumentNode] = None
    footer: Optional[DocumentNode] = None
    body: DocumentNode = field(default_factory=lambda: DocumentNode(id="body-1", type="body"))
    attrs: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class DocumentTree:
    version: str = "document-tree-v1"
    metadata: Dict[str, Any] = field(default_factory=dict)
    style_library: Dict[str, Any] = field(default_factory=dict)
    numbering_library: Dict[str, Any] = field(default_factory=dict)
    asset_library: Dict[str, Any] = field(default_factory=dict)
    sections: List[SectionNode] = field(default_factory=list)
    references: List[Any] = field(default_factory=list)
    bookmarks: List[Any] = field(default_factory=list)
    cross_references: List[Any] = field(default_factory=list)
    layout_constraints: Dict[str, Any] = field(default_factory=dict)
    audit_log: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
