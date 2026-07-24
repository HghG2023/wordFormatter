from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from lxml import etree

from document_engine.input.package_inventory import sha256_file


@dataclass(frozen=True)
class StyleCatalogEntry:
    """One concrete Word style and its direct dependency references."""

    style_id: str
    style_name: str
    style_type: str
    based_on: str | None = None
    next_style: str | None = None
    linked_style: str | None = None
    numbering_id: int | None = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class StyleCatalog:
    """Serializable template style catalog used before RenderTree construction."""

    template_uid: str
    template_hash: str
    source_path: str
    entries: list[StyleCatalogEntry] = field(default_factory=list)
    schema_version: str = "style-catalog-v1"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "template_uid": self.template_uid,
            "template_hash": self.template_hash,
            "source_path": self.source_path,
            "entries": [entry.to_dict() for entry in self.entries],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StyleCatalog":
        return cls(
            template_uid=str(data.get("template_uid", "")),
            template_hash=str(data.get("template_hash", "")),
            source_path=str(data.get("source_path", "")),
            entries=[StyleCatalogEntry(**item) for item in data.get("entries", [])],
            schema_version=str(data.get("schema_version", "style-catalog-v1")),
        )

    def by_id(self) -> Dict[str, StyleCatalogEntry]:
        return {entry.style_id: entry for entry in self.entries}

    def by_name(self) -> Dict[str, list[StyleCatalogEntry]]:
        indexed: Dict[str, list[StyleCatalogEntry]] = {}
        for entry in self.entries:
            indexed.setdefault(entry.style_name, []).append(entry)
        return indexed

    def resolve_unique(self, candidate: str, expected_type: str | None = None) -> StyleCatalogEntry | None:
        """Resolve an exact id first, otherwise an exact unique display name."""

        entry = self.by_id().get(candidate)
        if entry and (expected_type is None or entry.style_type == expected_type):
            return entry
        entries = [item for item in self.by_name().get(candidate, []) if expected_type is None or item.style_type == expected_type]
        return entries[0] if len(entries) == 1 else None


def build_style_catalog(
    source_docx: str | Path,
    *,
    template_uid: str | None = None,
) -> StyleCatalog:
    """Read exact style ids, display names, types, and direct dependencies."""

    source = Path(source_docx).resolve()
    template_hash = sha256_file(source)
    uid = template_uid or f"tpl_{template_hash.split(':', 1)[-1][:16]}"
    document = Document(str(source))
    entries = []
    for style in document.styles:
        style_id = str(getattr(style, "style_id", "") or "")
        style_name = str(getattr(style, "name", "") or "")
        if not style_id or not style_name:
            continue
        element = style.element
        entries.append(
            StyleCatalogEntry(
                style_id=style_id,
                style_name=style_name,
                style_type=_style_type(getattr(style, "type", None)),
                based_on=_child_val(element, "basedOn"),
                next_style=_child_val(element, "next"),
                linked_style=_child_val(element, "link"),
                numbering_id=_optional_int(_descendant_val(element, "numId")),
            )
        )
    return StyleCatalog(uid, template_hash, str(source), entries)


def profile_hash(profile_data: Dict[str, Any]) -> str:
    payload = json.dumps(profile_data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def _style_type(value: Any) -> str:
    mapping = {
        WD_STYLE_TYPE.PARAGRAPH: "paragraph",
        WD_STYLE_TYPE.CHARACTER: "character",
        WD_STYLE_TYPE.TABLE: "table",
        WD_STYLE_TYPE.LIST: "numbering",
    }
    return mapping.get(value, str(value).lower())


def _child_val(element: Any, local_name: str) -> str | None:
    for child in element:
        if etree.QName(child).localname == local_name:
            return _attribute_val(child)
    return None


def _descendant_val(element: Any, local_name: str) -> str | None:
    for child in element.iter():
        if etree.QName(child).localname == local_name:
            return _attribute_val(child)
    return None


def _attribute_val(element: Any) -> str | None:
    for key, value in element.attrib.items():
        if etree.QName(key).localname == "val":
            return str(value)
    return None


def _optional_int(value: str | None) -> int | None:
    return int(value) if value is not None and str(value).isdigit() else None
