from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict

from document_engine.template_style.anchor_mapping import StyleAnchorMapping


@dataclass
class TemplateProfile:
    name: str = "default"
    version: str = "1.0"
    styles: Dict[str, str] = field(default_factory=dict)
    numbering: Dict[str, Any] = field(default_factory=dict)
    layout: Dict[str, Any] = field(default_factory=dict)
    toc: Dict[str, Any] = field(default_factory=dict)
    header_footer: Dict[str, Any] = field(default_factory=dict)
    validation_rules: Dict[str, Any] = field(default_factory=dict)
    refinement: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TemplateProfile":
        return cls(
            name=data.get("name", "default"),
            version=str(data.get("version", "1.0")),
            styles=data.get("styles", {}),
            numbering=data.get("numbering", {}),
            layout=data.get("layout", {}),
            toc=data.get("toc", {}),
            header_footer=data.get("header_footer", {}),
            validation_rules=data.get("validation_rules", {}),
            refinement=data.get("refinement", {}),
        )

    def style_for(self, logical_key: str) -> str | None:
        return self.styles.get(logical_key)


@dataclass
class TemplateBundle:
    profile: TemplateProfile
    template_docx: Path | None = None
    style_mapping: Dict[str, Any] = field(default_factory=dict)
    reflection: Dict[str, Any] = field(default_factory=dict)
    source_type: str = "json-profile"
    source_path: Path | None = None
    template_uid: str | None = None
    anchor_mapping: StyleAnchorMapping | None = None
    anchor_mapping_path: Path | None = None
    validation_report_path: Path | None = None

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["template_docx"] = str(self.template_docx) if self.template_docx else None
        data["source_path"] = str(self.source_path) if self.source_path else None
        data["anchor_mapping_path"] = str(self.anchor_mapping_path) if self.anchor_mapping_path else None
        data["validation_report_path"] = str(self.validation_report_path) if self.validation_report_path else None
        data["anchor_mapping"] = self.anchor_mapping.to_dict() if self.anchor_mapping else None
        data["profile"] = self.profile.to_dict()
        return data
