from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Mapping


STYLE_BINDING_SCHEMA_VERSION = "style-binding-v1"


@dataclass(frozen=True)
class StyleBinding:
    """Validated mapping from semantic role to one concrete template style."""

    semantic_role: str
    style_id: str
    style_name: str
    style_type: str
    template_uid: str
    template_hash: str
    binding_source: str
    confidence: float
    validation_status: str
    dependencies: tuple[Dict[str, Any], ...] = field(default_factory=tuple)
    schema_version: str = STYLE_BINDING_SCHEMA_VERSION

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["dependencies"] = list(self.dependencies)
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "StyleBinding":
        payload = dict(data)
        payload["dependencies"] = tuple(dict(item) for item in payload.get("dependencies", ()))
        return cls(**payload)

    def validate(self) -> None:
        if not self.semantic_role or not self.style_id or not self.style_name:
            raise ValueError("StyleBinding requires semantic_role, style_id, and style_name.")
        if self.style_type not in {"paragraph", "character", "table", "numbering"}:
            raise ValueError(f"Unsupported style type: {self.style_type}")
        if self.validation_status != "valid":
            raise ValueError(f"Style binding is not valid: {self.semantic_role}")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Style binding confidence must be between 0 and 1.")
