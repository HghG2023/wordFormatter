from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict

from document_engine import __version__


MANIFEST_SCHEMA_VERSION = "run-manifest-v1"


@dataclass
class EngineConfig:
    """Serializable business configuration used by prepare and compile."""

    recognition_mode: str = "rules-only"
    provider_type: str = "rule-only"
    strictness: str = "strict"
    preserve_text: bool = True
    rewrite_numbering: bool = False
    direct_formatting_policy: str = "safe"
    style_conflict_policy: str = "replace-template-owned"
    caption_binding_threshold: float = 0.72
    review_threshold: float = 0.70
    template_uid: str = ""
    template_hash: str = ""
    schema_versions: Dict[str, str] = field(default_factory=dict)
    engine_version: str = field(default_factory=lambda: __version__)
    refinement: Dict[str, Any] = field(default_factory=dict)
    scope_policy: str = "legacy-all"
    selected_capabilities: list[str] = field(default_factory=list)
    capability_config: Dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if self.recognition_mode not in {"hybrid-strict", "hybrid-permissive", "rules-only", "external-file"}:
            raise ValueError(f"Unsupported recognition_mode: {self.recognition_mode}")
        if self.strictness not in {"strict", "permissive"}:
            raise ValueError(f"Unsupported strictness: {self.strictness}")
        if self.direct_formatting_policy not in {"none", "safe", "aggressive"}:
            raise ValueError(f"Unsupported direct_formatting_policy: {self.direct_formatting_policy}")
        if self.style_conflict_policy not in {"replace-template-owned", "block"}:
            raise ValueError(f"Unsupported style_conflict_policy: {self.style_conflict_policy}")
        if self.scope_policy not in {"legacy-all", "strict-selected"}:
            raise ValueError(f"Unsupported scope_policy: {self.scope_policy}")
        if self.scope_policy == "strict-selected":
            from document_engine.application.capabilities import validate_capability_selection

            validate_capability_selection(self.selected_capabilities, self.capability_config)
        if not self.preserve_text:
            raise ValueError("The first enterprise delivery requires preserve_text=true.")
        if self.rewrite_numbering:
            raise ValueError("Numbering rewrite is outside the enabled first-delivery path.")
        from document_engine.refinement.config import resolve_refinement_config

        refinement_payload = dict(self.refinement)
        if self.scope_policy == "strict-selected":
            refinement_payload.setdefault("scope_policy", self.scope_policy)
            refinement_payload.setdefault("selected_capabilities", list(self.selected_capabilities))
        self.refinement = resolve_refinement_config(explicit=refinement_payload or None).to_dict()

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class JobManifest:
    """Replay manifest for a prepared document workspace."""

    job_id: str
    document_id: str
    input_path: str
    source_sha256: str
    workspace: str
    template_source: str
    config: EngineConfig
    artifacts: Dict[str, str]
    created_at: str
    schema_version: str = MANIFEST_SCHEMA_VERSION

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["config"] = self.config.to_dict()
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "JobManifest":
        payload = dict(data)
        payload["config"] = EngineConfig(**payload.get("config", {}))
        return cls(**payload)
