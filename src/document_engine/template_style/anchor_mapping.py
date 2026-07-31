from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List

from document_engine.utils.json_io import from_json_file, to_json_file


@dataclass
class StyleAnchor:
    semantic_id: str
    anchor_type: str
    copy_mode: str
    source: str
    confidence: float
    reason: str = ""
    paragraph_index: int | None = None
    table_index: int | None = None
    row_index: int | None = None
    cell_index: int | None = None
    text_sample: str = ""
    style_id: str | None = None
    style_name: str | None = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StyleAnchor":
        return cls(**data)

    def style_candidates(self) -> List[str]:
        candidates: List[str] = []
        for value in (self.style_name, self.style_id):
            if value and value not in candidates:
                candidates.append(value)
        return candidates


@dataclass
class StyleAnchorMapping:
    template_uid: str
    source_filename: str
    source_sha256: str
    required_semantic_ids: List[str]
    anchors: Dict[str, StyleAnchor] = field(default_factory=dict)
    mapping_version: str = "1.0"
    created_at: str = ""
    detection: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "template_uid": self.template_uid,
            "source_filename": self.source_filename,
            "source_sha256": self.source_sha256,
            "mapping_version": self.mapping_version,
            "created_at": self.created_at,
            "detection": self.detection,
            "required_semantic_ids": list(self.required_semantic_ids),
            "anchors": {key: value.to_dict() for key, value in self.anchors.items()},
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StyleAnchorMapping":
        return cls(
            template_uid=data["template_uid"],
            source_filename=data.get("source_filename", ""),
            source_sha256=data.get("source_sha256", ""),
            required_semantic_ids=list(data.get("required_semantic_ids", [])),
            anchors={key: StyleAnchor.from_dict(value) for key, value in data.get("anchors", {}).items()},
            mapping_version=str(data.get("mapping_version", "1.0")),
            created_at=data.get("created_at", ""),
            detection=dict(data.get("detection", {})),
        )

    def save(self, path: str | Path) -> Path:
        return to_json_file(self.to_dict(), path)

    @classmethod
    def load(cls, path: str | Path) -> "StyleAnchorMapping":
        return cls.from_dict(from_json_file(path))

    def style_candidates(self) -> List[str]:
        candidates: List[str] = []
        for anchor in self.anchors.values():
            for candidate in anchor.style_candidates():
                if candidate not in candidates:
                    candidates.append(candidate)
        return candidates
