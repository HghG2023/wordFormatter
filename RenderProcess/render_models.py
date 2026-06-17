from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class RenderOperation:
    op: str
    target_refs: List[str] = field(default_factory=list)
    payload: Dict[str, Any] = field(default_factory=dict)
    depends_on: List[str] = field(default_factory=list)
    node_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RenderNode:
    id: str
    document_node_id: str
    source_refs: List[str] = field(default_factory=list)
    render_type: str = "paragraph"
    style_name: Optional[str] = None
    numbering: Dict[str, Any] = field(default_factory=dict)
    layout: Dict[str, Any] = field(default_factory=dict)
    attrs: Dict[str, Any] = field(default_factory=dict)
    operations: List[RenderOperation] = field(default_factory=list)
    children: List["RenderNode"] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RenderSection:
    id: str
    document_section_id: str
    page_setup: Dict[str, Any] = field(default_factory=dict)
    header: Optional[RenderNode] = None
    footer: Optional[RenderNode] = None
    body: List[RenderNode] = field(default_factory=list)
    operations: List[RenderOperation] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RenderDocument:
    version: str = "render-tree-v1"
    metadata: Dict[str, Any] = field(default_factory=dict)
    template_profile: Dict[str, Any] = field(default_factory=dict)
    numbering_library: Dict[str, Any] = field(default_factory=dict)
    caption_library: Dict[str, Any] = field(default_factory=dict)
    layout_constraints: Dict[str, Any] = field(default_factory=dict)
    sections: List[RenderSection] = field(default_factory=list)
    operations: List[RenderOperation] = field(default_factory=list)
    audit_log: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
