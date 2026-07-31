from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict

from document_engine.refinement.contracts import TextSpan


MICRO_TYPOGRAPHY_SCHEMA_VERSION = "micro-typography-v2"
MICRO_TYPOGRAPHY_RULE_VERSION = "micro-typography-rules-v2.0"


@dataclass(frozen=True)
class ContextPath:
    part: str
    story_id: str
    section_id: str | None
    container_type: str
    container_id: str | None
    semantic_role: str | None
    object_id: str
    paragraph_id: str | None
    run_ids: tuple[str, ...] = ()
    relation: str | None = None
    logical_position: Dict[str, Any] = field(default_factory=dict)
    rendered_position: Dict[str, Any] | None = None

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["run_ids"] = list(self.run_ids)
        return data


@dataclass(frozen=True)
class TextAtom:
    atom_id: str
    source_id: str
    span: TextSpan
    text: str
    script: str
    category: str
    language: str
    token_type: str
    protected: bool
    protection_reasons: tuple[str, ...] = ()
    run_ids: tuple[str, ...] = ()
    style_fingerprint: str = ""

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["span"] = self.span.to_dict()
        data["protection_reasons"] = list(self.protection_reasons)
        data["run_ids"] = list(self.run_ids)
        return data


@dataclass(frozen=True)
class LanguageSpan:
    span_id: str
    source_id: str
    span: TextSpan
    script: str
    language: str
    token_type: str
    protected: bool
    protection_reasons: tuple[str, ...] = ()
    sample: str = ""

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["span"] = self.span.to_dict()
        data["protection_reasons"] = list(self.protection_reasons)
        return data


@dataclass(frozen=True)
class ResolvedTextPolicy:
    policy_id: str
    object_id: str
    span_id: str
    properties: Dict[str, Any]
    resolution_trace: Dict[str, tuple[str, ...]]
    allow_text_normalization: bool
    preserve_business_content: bool
    policy_hash: str

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["resolution_trace"] = {key: list(value) for key, value in sorted(self.resolution_trace.items())}
        return data


@dataclass(frozen=True)
class CleanupFinding:
    finding_id: str
    source_id: str
    object_id: str
    kind: str
    source_span: TextSpan | None
    evidence: tuple[str, ...]
    risk: str
    safe_to_apply: bool
    review_reason: str | None
    exact_before: str | None = None
    exact_after: str | None = None
    table_address: Dict[str, int] | None = None

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["source_span"] = self.source_span.to_dict() if self.source_span else None
        data["evidence"] = list(self.evidence)
        return data


@dataclass(frozen=True)
class TextChange:
    change_id: str
    source_id: str
    span: TextSpan
    exact_before: str
    exact_after: str
    reason: str
    business_content_invariant: bool = True
    table_address: Dict[str, int] | None = None

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["span"] = self.span.to_dict()
        return data


@dataclass
class ParagraphAnalysis:
    source_id: str
    text: str
    exact_visible_text_hash: str
    business_content_hash: str
    xml_hash: str
    context: ContextPath
    language_spans: list[LanguageSpan] = field(default_factory=list)
    cleanup_findings: list[CleanupFinding] = field(default_factory=list)
    table_address: Dict[str, int] | None = None

    def to_dict(self, *, include_text: bool = False) -> Dict[str, Any]:
        result = {
            "source_id": self.source_id,
            "text_length": len(self.text),
            "text_sample": self.text[:80],
            "exact_visible_text_hash": self.exact_visible_text_hash,
            "business_content_hash": self.business_content_hash,
            "xml_hash": self.xml_hash,
            "context": self.context.to_dict(),
            "language_spans": [item.to_dict() for item in self.language_spans],
            "cleanup_findings": [item.to_dict() for item in self.cleanup_findings],
            "table_address": self.table_address,
        }
        if include_text:
            result["text"] = self.text
        return result


@dataclass
class MicroTypographyAnalysis:
    schema_version: str = MICRO_TYPOGRAPHY_SCHEMA_VERSION
    rule_version: str = MICRO_TYPOGRAPHY_RULE_VERSION
    source_sha256: str = ""
    config_hash: str = ""
    exact_visible_text_hash: str = ""
    business_content_hash: str = ""
    paragraphs: list[ParagraphAnalysis] = field(default_factory=list)
    policies: list[ResolvedTextPolicy] = field(default_factory=list)
    review_items: list[Dict[str, Any]] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self, *, include_text: bool = False) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "rule_version": self.rule_version,
            "source_sha256": self.source_sha256,
            "config_hash": self.config_hash,
            "exact_visible_text_hash": self.exact_visible_text_hash,
            "business_content_hash": self.business_content_hash,
            "paragraphs": [item.to_dict(include_text=include_text) for item in self.paragraphs],
            "policies": [item.to_dict() for item in self.policies],
            "review_items": sorted(self.review_items, key=lambda item: str(item.get("review_id", ""))),
            "metrics": dict(sorted(self.metrics.items())),
        }


@dataclass
class MicroTypographyPlan:
    schema_version: str = MICRO_TYPOGRAPHY_SCHEMA_VERSION
    rule_version: str = MICRO_TYPOGRAPHY_RULE_VERSION
    source_sha256: str = ""
    config_hash: str = ""
    analysis_hash: str = ""
    status: str = "planned"
    intents: list[Dict[str, Any]] = field(default_factory=list)
    exact_change_manifest: list[TextChange] = field(default_factory=list)
    review_items: list[Dict[str, Any]] = field(default_factory=list)
    policy_hashes: list[str] = field(default_factory=list)
    expected_paragraph_delta: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "rule_version": self.rule_version,
            "source_sha256": self.source_sha256,
            "config_hash": self.config_hash,
            "analysis_hash": self.analysis_hash,
            "status": self.status,
            "intents": sorted(self.intents, key=lambda item: str(item.get("intent_id", ""))),
            "exact_change_manifest": [item.to_dict() for item in sorted(self.exact_change_manifest, key=lambda item: item.change_id)],
            "review_items": sorted(self.review_items, key=lambda item: str(item.get("review_id", ""))),
            "policy_hashes": sorted(set(self.policy_hashes)),
            "expected_paragraph_delta": self.expected_paragraph_delta,
        }
