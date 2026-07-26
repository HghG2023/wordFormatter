from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, Mapping


SOURCE_REFERENCE_SCHEMA_VERSION = "source-reference-v1"


@dataclass(frozen=True)
class SourceReference:
    """Stable location and identity for an object in a source package."""

    source_id: str
    part_name: str
    body_order: int
    object_kind: str
    xml_tag: str
    xml_path: str
    paragraph_index: int | None = None
    table_index: int | None = None
    relationship_ids: tuple[str, ...] = field(default_factory=tuple)
    fingerprint: str = ""
    schema_version: str = SOURCE_REFERENCE_SCHEMA_VERSION

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["relationship_ids"] = list(self.relationship_ids)
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SourceReference":
        payload = dict(data)
        payload["relationship_ids"] = tuple(str(value) for value in payload.get("relationship_ids", ()))
        return cls(**payload)

    @property
    def legacy_ref(self) -> str:
        """Return the historical ref for compatibility diagnostics only."""

        if self.paragraph_index is not None:
            return f"paragraph:{self.paragraph_index}"
        if self.table_index is not None:
            return f"table:{self.table_index}"
        return self.source_id


SourceReferenceLike = SourceReference | Mapping[str, Any] | str


def source_id_of(value: SourceReferenceLike | None) -> str:
    """Return the stable source id while accepting historical string refs."""

    if isinstance(value, SourceReference):
        return value.source_id
    if isinstance(value, Mapping):
        return str(value.get("source_id") or value.get("legacy_ref") or "")
    return str(value or "")


def source_ref_to_dict(value: SourceReferenceLike) -> Dict[str, Any] | str:
    """Serialize a source reference without discarding legacy compatibility."""

    if isinstance(value, SourceReference):
        return value.to_dict()
    if isinstance(value, Mapping):
        return dict(value)
    return value


def parse_source_ref(value: SourceReferenceLike) -> SourceReferenceLike:
    """Convert structured mappings to SourceReference and leave legacy refs intact."""

    if isinstance(value, SourceReference):
        return value
    if isinstance(value, Mapping) and value.get("source_id"):
        return SourceReference.from_dict(value)
    return str(value)


def relationship_ids_of(value: SourceReferenceLike) -> list[str]:
    """Return relationship ids from a structured reference."""

    if isinstance(value, SourceReference):
        return list(value.relationship_ids)
    if isinstance(value, Mapping):
        return [str(item) for item in value.get("relationship_ids", [])]
    return []


def ensure_unique_source_ids(refs: Iterable[SourceReferenceLike]) -> list[str]:
    """Return duplicate source ids for validation and audit reporting."""

    seen: set[str] = set()
    duplicates: list[str] = []
    for ref in refs:
        source_id = source_id_of(ref)
        if source_id in seen and source_id not in duplicates:
            duplicates.append(source_id)
        seen.add(source_id)
    return duplicates
