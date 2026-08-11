from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, Mapping

from document_engine.utils.errors import DecisionContractError

from .semantic_roles import ROLE_REGISTRY, get_role, normalize_role


REQUEST_SCHEMA_VERSION = "structure-decision-request-v1"
RESPONSE_SCHEMA_VERSION = "structure-decision-response-v1"
RESOLVED_SCHEMA_VERSION = "resolved-decisions-v1"


def canonical_json_hash(payload: Mapping[str, Any]) -> str:
    """Hash JSON deterministically using UTF-8 and stable key ordering."""

    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=_json_default).encode("utf-8")
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


@dataclass(frozen=True)
class DecisionProviderInfo:
    """Provider metadata that never exposes credentials or vendor objects."""

    provider_type: str
    model: str = ""
    provider_version: str = "1"

    def to_dict(self) -> Dict[str, str]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> "DecisionProviderInfo":
        payload = data or {}
        return cls(
            provider_type=str(payload.get("provider_type", "unknown")),
            model=str(payload.get("model", "")),
            provider_version=str(payload.get("provider_version", "1")),
        )


@dataclass
class StructureDecision:
    """One semantic decision tied to a stable source id."""

    source_id: str
    role: str
    level: int | None = None
    confidence: float = 0.0
    reason_codes: list[str] = field(default_factory=list)
    alternatives: list[Dict[str, Any]] = field(default_factory=list)
    binding_suggestion: Dict[str, Any] | None = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "StructureDecision":
        required = {"source_id", "role", "level", "confidence", "reason_codes", "alternatives"}
        missing = sorted(required - set(data))
        if missing:
            raise DecisionContractError("Decision is missing required fields.", details={"missing_fields": missing})
        if not isinstance(data.get("source_id"), str) or not data.get("source_id"):
            raise DecisionContractError("Decision source_id must be a non-empty string.")
        if not isinstance(data.get("role"), str) or not data.get("role"):
            raise DecisionContractError("Decision role must be a non-empty string.")
        level = data.get("level")
        if level is not None and (not isinstance(level, int) or isinstance(level, bool)):
            raise DecisionContractError("Decision level must be an integer or null.")
        confidence = data.get("confidence")
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
            raise DecisionContractError("Decision confidence must be numeric.")
        reason_codes = data.get("reason_codes")
        if not isinstance(reason_codes, list) or not reason_codes or any(not isinstance(item, str) or not item.strip() for item in reason_codes):
            raise DecisionContractError("Decision reason_codes must contain at least one non-empty string.")
        alternatives = data.get("alternatives")
        if not isinstance(alternatives, list) or any(not isinstance(item, Mapping) for item in alternatives):
            raise DecisionContractError("Decision alternatives must be an array of objects.")
        return cls(
            source_id=data["source_id"],
            role=data["role"],
            level=_optional_int(level),
            confidence=float(confidence),
            reason_codes=[item.strip() for item in reason_codes],
            alternatives=[dict(item) for item in alternatives],
            binding_suggestion=dict(data["binding_suggestion"]) if isinstance(data.get("binding_suggestion"), Mapping) else None,
        )


@dataclass
class StructureDecisionRequest:
    """Serializable decision package supplied to any semantic provider."""

    document_id: str
    document_summary: Dict[str, Any]
    allowed_roles: list[str]
    blocks: list[Dict[str, Any]]
    context_windows: list[Dict[str, Any]]
    rule_evidence: list[Dict[str, Any]]
    constraints: Dict[str, Any]
    request_hash: str = ""
    schema_version: str = REQUEST_SCHEMA_VERSION

    def unsigned_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "document_id": self.document_id,
            "document_summary": self.document_summary,
            "allowed_roles": self.allowed_roles,
            "blocks": self.blocks,
            "context_windows": self.context_windows,
            "rule_evidence": self.rule_evidence,
            "constraints": self.constraints,
        }

    def compute_hash(self) -> str:
        return canonical_json_hash(self.unsigned_dict())

    def finalize(self) -> "StructureDecisionRequest":
        self.request_hash = self.compute_hash()
        return self

    def validate(self) -> None:
        if self.schema_version != REQUEST_SCHEMA_VERSION:
            raise DecisionContractError(
                f"Unsupported decision request schema: {self.schema_version}",
                details={"expected": REQUEST_SCHEMA_VERSION},
            )
        if not self.document_id or not isinstance(self.blocks, list):
            raise DecisionContractError("Decision request is missing document_id or blocks.")
        unknown_roles = [role for role in self.allowed_roles if role not in ROLE_REGISTRY]
        if unknown_roles:
            raise DecisionContractError("Decision request contains unknown roles.", details={"roles": unknown_roles})
        source_ids = [str(block.get("source_id", "")) for block in self.blocks]
        if any(not source_id for source_id in source_ids) or len(source_ids) != len(set(source_ids)):
            raise DecisionContractError("Decision request source_ids must be present and unique.")
        expected = self.compute_hash()
        if not self.request_hash:
            raise DecisionContractError("Decision request_hash is missing.")
        if self.request_hash != expected:
            raise DecisionContractError(
                "Decision request_hash does not match request payload.",
                code="DECISION_REQUEST_HASH_MISMATCH",
                details={"expected": expected, "actual": self.request_hash},
            )

    def to_dict(self) -> Dict[str, Any]:
        data = self.unsigned_dict()
        data["request_hash"] = self.request_hash or self.compute_hash()
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], *, validate: bool = True) -> "StructureDecisionRequest":
        request = cls(
            schema_version=str(data.get("schema_version", "")),
            document_id=str(data.get("document_id", "")),
            document_summary=dict(data.get("document_summary", {})),
            allowed_roles=[str(item) for item in data.get("allowed_roles", [])],
            blocks=[dict(item) for item in data.get("blocks", [])],
            context_windows=[dict(item) for item in data.get("context_windows", [])],
            rule_evidence=[dict(item) for item in data.get("rule_evidence", [])],
            constraints=dict(data.get("constraints", {})),
            request_hash=str(data.get("request_hash", "")),
        )
        if validate:
            request.validate()
        return request


@dataclass
class StructureDecisionResponse:
    """Validated, provider-neutral semantic response."""

    request_hash: str
    provider: DecisionProviderInfo
    decisions: list[StructureDecision]
    warnings: list[Dict[str, Any]] = field(default_factory=list)
    schema_version: str = RESPONSE_SCHEMA_VERSION

    def validate(self, request: StructureDecisionRequest | None = None) -> None:
        if self.schema_version != RESPONSE_SCHEMA_VERSION:
            raise DecisionContractError(
                f"Unsupported decision response schema: {self.schema_version}",
                details={"expected": RESPONSE_SCHEMA_VERSION},
            )
        if request and self.request_hash != request.request_hash:
            raise DecisionContractError(
                "Decision response request_hash does not match the request.",
                code="DECISION_REQUEST_HASH_MISMATCH",
                details={"expected": request.request_hash, "actual": self.request_hash},
            )
        source_ids = [decision.source_id for decision in self.decisions]
        if any(not source_id for source_id in source_ids) or len(source_ids) != len(set(source_ids)):
            raise DecisionContractError("Decision response source_ids must be present and unique.")
        request_blocks = {str(block.get("source_id")): block for block in request.blocks} if request else {}
        if request:
            unknown = sorted(set(source_ids) - set(request_blocks))
            required = {
                source_id
                for source_id, block in request_blocks.items()
                if bool(block.get("must_decide", True))
            }
            missing = sorted(required - set(source_ids))
            if unknown or missing:
                raise DecisionContractError(
                    "Decision response coverage is invalid.",
                    details={"unknown_source_ids": unknown, "missing_source_ids": missing},
                )
        for decision in self.decisions:
            decision.role = normalize_role(decision.role, decision.level)
            if decision.role not in ROLE_REGISTRY:
                raise DecisionContractError("Decision contains an unknown role.", details={"role": decision.role})
            definition = get_role(decision.role)
            if not 0.0 <= decision.confidence <= 1.0:
                raise DecisionContractError("Decision confidence must be between 0 and 1.", details={"source_id": decision.source_id})
            if not decision.reason_codes or any(not str(item).strip() for item in decision.reason_codes):
                raise DecisionContractError("Decision reason_codes must contain at least one non-empty string.", details={"source_id": decision.source_id})
            if decision.role.startswith("heading.level_"):
                role_level = int(decision.role.rsplit("_", 1)[-1])
                if decision.level is None:
                    decision.level = role_level
                if decision.level != role_level or not 1 <= role_level <= 6:
                    raise DecisionContractError("Heading role and level are inconsistent.", details=decision.to_dict())
            elif decision.level is not None and not definition.allows_level:
                raise DecisionContractError("Level is not allowed for this role.", details=decision.to_dict())
            if request:
                block = request_blocks[decision.source_id]
                allowed_roles = list(dict.fromkeys(str(item) for item in block.get("allowed_roles", request.allowed_roles)))
                allowed = set(allowed_roles)
                if decision.role not in allowed:
                    raise DecisionContractError(
                        "Role is not allowed for source block.",
                        details={
                            "source_id": decision.source_id,
                            "role": decision.role,
                            "level": decision.level,
                            "allowed_roles": allowed_roles,
                            "object_kind": str(block.get("object_kind", "")),
                        },
                    )
                raw_type = str(block.get("object_kind", ""))
                if raw_type and raw_type not in definition.accepted_raw_types:
                    raise DecisionContractError(
                        "Role is incompatible with source object kind.",
                        details={"source_id": decision.source_id, "role": decision.role, "object_kind": raw_type},
                    )
        if self.decisions and all(decision.confidence == 0.0 for decision in self.decisions):
            raise DecisionContractError("Decision response cannot contain an all-zero confidence batch.")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "request_hash": self.request_hash,
            "provider": self.provider.to_dict(),
            "decisions": [decision.to_dict() for decision in self.decisions],
            "warnings": self.warnings,
        }

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, Any],
        *,
        request: StructureDecisionRequest | None = None,
        validate: bool = True,
    ) -> "StructureDecisionResponse":
        response = cls(
            schema_version=str(data.get("schema_version", "")),
            request_hash=str(data.get("request_hash", "")),
            provider=DecisionProviderInfo.from_dict(data.get("provider")),
            decisions=[StructureDecision.from_dict(item) for item in data.get("decisions", [])],
            warnings=[dict(item) for item in data.get("warnings", [])],
        )
        if validate:
            response.validate(request)
        return response


@dataclass
class ResolvedDecision:
    """Final semantic decision plus resolver repairs and review status."""

    source_id: str
    role: str
    level: int | None
    confidence: float
    original_decision: Dict[str, Any]
    reason_codes: list[str] = field(default_factory=list)
    repairs: list[Dict[str, Any]] = field(default_factory=list)
    review_required: bool = False
    review_reasons: list[str] = field(default_factory=list)
    caption_binding: Dict[str, Any] | None = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def resolved_payload(
    request_hash: str,
    resolved: Iterable[ResolvedDecision],
    audit_log: list[Dict[str, Any]],
) -> Dict[str, Any]:
    """Build the versioned resolved-decisions artifact."""

    decisions = [item.to_dict() for item in resolved]
    return {
        "schema_version": RESOLVED_SCHEMA_VERSION,
        "request_hash": request_hash,
        "decisions": decisions,
        "required_review_count": sum(1 for item in decisions if item.get("review_required")),
        "audit_log": audit_log,
    }


def _optional_int(value: Any) -> int | None:
    return None if value is None or value == "" else int(value)


def _json_default(value: Any) -> Any:
    if hasattr(value, "to_dict"):
        return value.to_dict()
    raise TypeError(f"Cannot serialize value for canonical hash: {type(value)!r}")
