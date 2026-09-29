from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


PIPELINE_STATUSES = frozenset({"passed", "review_required", "blocked", "failed"})
RELEASE_STATUSES = frozenset({"not_ready", "pending_approval", "released"})
REVIEW_ACTIONS = frozenset({
    "accept_proposal",
    "choose_alternative",
    "override_label",
    "adjust_parameters",
    "skip_target",
    "block_job",
})


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


@dataclass
class FormattingJobSpec:
    """Serializable user intent for the local application service."""

    input_path: str
    template_path: str | None = None
    template_type: str = "auto"
    recognition_policy: str = "deepseek-rules"
    capabilities: list[str] = field(default_factory=lambda: [
        "heading_style", "paragraph_style", "table_style", "image_layout", "caption_style",
    ])
    capability_config: dict[str, dict[str, Any]] = field(default_factory=dict)
    cloud_consent: bool = False
    strict: bool = True
    reviewer_name: str = ""
    schema_version: str = "formatting-job-spec-v1"

    def validate(self) -> None:
        source = Path(self.input_path)
        if source.suffix.lower() != ".docx":
            raise ValueError("input_path must point to a DOCX file")
        if self.recognition_policy not in {"deepseek-rules", "rules-manual"}:
            raise ValueError("recognition_policy must be deepseek-rules or rules-manual")
        if self.recognition_policy == "deepseek-rules" and not self.cloud_consent:
            raise ValueError("DeepSeek classification requires explicit cloud_consent=true")
        if self.template_type not in {"auto", "docx-template", "docx-bundle", "json-profile", "template-uid"}:
            raise ValueError(f"Unsupported template_type: {self.template_type}")
        if not self.capabilities or len(self.capabilities) != len(set(self.capabilities)):
            raise ValueError("capabilities must contain unique capability IDs")
        from .capabilities import validate_capability_selection

        validate_capability_selection(self.capabilities, self.capability_config)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "FormattingJobSpec":
        result = cls(**dict(value))
        result.validate()
        return result


@dataclass
class ReviewItem:
    review_id: str
    stage: str
    object_type: str
    source_ids: list[str]
    current_value: Any
    proposed_value: Any
    candidates: list[dict[str, Any]] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)
    confidence: float | None = None
    severity: str = "S2"
    blocking: bool = False
    allowed_actions: list[str] = field(default_factory=lambda: ["accept_proposal", "choose_alternative", "override_label", "block_job"])
    plan_revision: int = 1
    preview_reference: dict[str, Any] | None = None
    status: str = "pending"
    schema_version: str = "review-item-v2"

    def __post_init__(self) -> None:
        if self.stage not in {"pre_apply", "post_verify"}:
            raise ValueError(f"Unsupported review stage: {self.stage}")
        unknown = set(self.allowed_actions) - REVIEW_ACTIONS
        if unknown:
            raise ValueError(f"Unsupported review actions: {sorted(unknown)}")
        if self.severity in {"S0", "S1"}:
            self.blocking = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ReviewDecision:
    review_id: str
    action: str
    reviewer: str
    expected_revision: int
    value: dict[str, Any] = field(default_factory=dict)
    rationale: str = ""
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "review-decision-v1"

    def __post_init__(self) -> None:
        if self.action not in REVIEW_ACTIONS:
            raise ValueError(f"Unsupported review action: {self.action}")
        if not self.reviewer.strip():
            raise ValueError("reviewer is required")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ReleaseApproval:
    job_id: str
    reviewer: str
    job_spec_hash: str
    plan_hash: str
    docx_hash: str
    gate_snapshot: dict[str, Any]
    created_at: str = field(default_factory=utc_now)
    approval_id: str = field(default_factory=lambda: f"approval_{uuid.uuid4().hex}")
    approval_hash: str = ""
    schema_version: str = "release-approval-v1"

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        if not value["approval_hash"]:
            unsigned = dict(value)
            unsigned.pop("approval_hash", None)
            value["approval_hash"] = canonical_hash(unsigned)
        return value


@dataclass(frozen=True)
class FeedbackRecord:
    job_id: str
    document_hash: str
    source_id: str
    object_type: str
    features: dict[str, Any]
    rule_prediction: dict[str, Any]
    flash_prediction: dict[str, Any]
    pro_prediction: dict[str, Any]
    human_value: dict[str, Any]
    reviewer: str
    provenance: dict[str, Any]
    created_at: str = field(default_factory=utc_now)
    feedback_id: str = field(default_factory=lambda: f"feedback_{uuid.uuid4().hex}")
    schema_version: str = "feedback-record-v1"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
