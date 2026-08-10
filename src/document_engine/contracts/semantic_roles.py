from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Dict, Iterable


@dataclass(frozen=True)
class SemanticRoleDefinition:
    """Declarative behavior for one semantic role."""

    role_id: str
    category: str
    participates_in_heading_tree: bool
    allows_level: bool
    default_style_key: str | None
    accepted_raw_types: tuple[str, ...]
    render_strategy: str
    passthrough_strategy: str = "preserve"
    requires_review: bool = False
    implemented: bool = True

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def _role(
    role_id: str,
    category: str,
    *,
    heading: bool = False,
    level: bool = False,
    style: str | None = None,
    raw: tuple[str, ...] = ("paragraph",),
    render: str = "paragraph_style",
    review: bool = False,
    implemented: bool = True,
) -> SemanticRoleDefinition:
    return SemanticRoleDefinition(role_id, category, heading, level, style, raw, render, "preserve", review, implemented)


_IMPLEMENTED = [
    _role("document", "document", raw=(), render="container"),
    _role("document_title", "title", style="document_title"),
    *[
        _role(
            f"heading.level_{level}",
            "heading",
            heading=True,
            level=True,
            style=f"heading.level_{level}",
        )
        for level in range(1, 7)
    ],
    _role("paragraph.normal", "paragraph", style="paragraph.normal"),
    _role("figure", "asset", raw=("figure_container",), render="preserve_object"),
    _role("figure.container", "asset_container", style="figure.container", raw=("figure_container",), render="paragraph_style"),
    _role("caption.figure", "caption", style="caption.figure"),
    _role("table", "asset", raw=("table",), render="preserve_object"),
    _role("table.normal", "asset", style="table.normal", raw=("table",), render="table_style"),
    _role("caption.table", "caption", style="caption.table"),
    _role("caption.formula", "caption", style="caption.formula"),
    _role("formula.normal", "formula", style="formula.normal"),
    *[
        _role(f"paragraph.{name}", "paragraph", style=f"paragraph.{name}")
        for name in ("quote", "note", "warning", "conclusion", "recommendation", "example", "code")
    ],
    _role("list.item", "list", style="list.item"),
    _role("step", "list", style="step"),
    _role("clause", "list", style="clause"),
    _role("appendix.heading", "appendix", heading=True, level=True, style="appendix.heading"),
    _role("bibliography.entry", "bibliography", style="bibliography.entry"),
    _role("reference.entry", "bibliography", style="bibliography.entry"),
    _role("footnote.normal", "note", style="footnote.normal"),
    _role("endnote.normal", "note", style="endnote.normal"),
    _role("unknown", "unknown", raw=("unknown", "section_break"), render="preserve_object", review=True),
    _role("passthrough", "passthrough", raw=("paragraph", "table", "figure_container", "unknown", "section_break"), render="preserve_object"),
]

_RESERVED_IDS = [
    "cover",
    "document_subtitle",
    "author",
    "organization",
    "date",
    "abstract",
    "keywords",
    "toc",
    "list",
    "quote",
    "formula",
    "references",
    "reference.item",
    "appendix",
    "acknowledgement",
    "footnote",
    "endnote",
    "header",
    "footer",
    "page_break",
    "section_break",
    "bookmark",
    "field",
    "cross_reference",
]

_RESERVED = [
    _role(role_id, "reserved", render="preserve_object", review=True, implemented=False)
    for role_id in _RESERVED_IDS
]

ROLE_REGISTRY: Dict[str, SemanticRoleDefinition] = {
    definition.role_id: definition for definition in (*_IMPLEMENTED, *_RESERVED)
}


ROLE_ALIASES = {
    "heading": "heading.level_1",
    "paragraph": "paragraph.normal",
    "caption": "caption.figure",
    "image": "figure.container",
    "figure_container": "figure.container",
    "normal": "paragraph.normal",
    **{name: f"paragraph.{name}" for name in ("quote", "note", "warning", "conclusion", "recommendation", "example", "code")},
    "list_item": "list.item",
    "reference_item": "bibliography.entry",
}


def normalize_role(role_id: str, level: int | None = None, caption_type: str | None = None) -> str:
    """Normalize provider aliases without silently inventing unsupported roles."""

    value = str(role_id or "").strip().lower().replace("-", "_")
    if value == "heading" and level:
        value = f"heading.level_{level}"
    elif value == "caption" and caption_type in {"figure", "table"}:
        value = f"caption.{caption_type}"
    value = ROLE_ALIASES.get(value, value)
    return value


def get_role(role_id: str) -> SemanticRoleDefinition:
    """Return a registered role or fail visibly."""

    try:
        return ROLE_REGISTRY[role_id]
    except KeyError as exc:
        raise ValueError(f"Unknown semantic role: {role_id}") from exc


def allowed_roles_for(raw_type: str) -> list[str]:
    """Return roles compatible with a raw object type."""

    return [
        role_id
        for role_id, definition in ROLE_REGISTRY.items()
        if raw_type in definition.accepted_raw_types
    ]


def export_role_registry(role_ids: Iterable[str] | None = None) -> list[Dict[str, object]]:
    """Serialize registry definitions for decision requests and documentation."""

    selected = list(role_ids) if role_ids is not None else list(ROLE_REGISTRY)
    return [get_role(role_id).to_dict() for role_id in selected]
