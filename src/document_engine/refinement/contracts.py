from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, Mapping


PLAN_SCHEMA_VERSION = "document-refinement-plan-v1"
INVENTORY_SCHEMA_VERSION = "native-word-inventory-v1"


@dataclass(frozen=True, order=True)
class TextSpan:
    start: int
    end: int

    def __post_init__(self) -> None:
        if self.start < 0 or self.end < self.start:
            raise ValueError(f"Invalid text span: [{self.start}, {self.end})")

    @property
    def length(self) -> int:
        return self.end - self.start

    def overlaps(self, other: "TextSpan") -> bool:
        return self.start < other.end and other.start < self.end

    def contains(self, other: "TextSpan") -> bool:
        return self.start <= other.start and self.end >= other.end

    def adjacent(self, other: "TextSpan") -> bool:
        return self.end == other.start or other.end == self.start

    def to_dict(self) -> Dict[str, int]:
        return {"start": self.start, "end": self.end}

    @classmethod
    def from_value(cls, value: "TextSpan | Mapping[str, Any] | None") -> "TextSpan | None":
        if value is None or isinstance(value, cls):
            return value
        return cls(int(value["start"]), int(value["end"]))


@dataclass(frozen=True)
class NodeSlice:
    node_index: int
    node_path: str
    span: TextSpan
    local_start: int
    local_end: int
    node_kind: str = "text"
    risk_flags: tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["span"] = self.span.to_dict()
        data["risk_flags"] = list(self.risk_flags)
        return data


@dataclass(frozen=True)
class RunSlice:
    run_index: int
    span: TextSpan
    local_start: int
    local_end: int
    text_hash: str
    structural_fingerprint: str
    node_slices: tuple[NodeSlice, ...] = ()
    risk_flags: tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["span"] = self.span.to_dict()
        data["node_slices"] = [item.to_dict() for item in self.node_slices]
        data["risk_flags"] = list(self.risk_flags)
        return data


@dataclass
class ParagraphTextMap:
    source_id: str
    part_name: str
    paragraph_index: int
    visible_text: str
    normalized_text: str
    text_hash: str
    structural_fingerprint: str
    run_slices: list[RunSlice] = field(default_factory=list)
    risk_flags: list[str] = field(default_factory=list)

    def slices_for(self, span: TextSpan) -> list[RunSlice]:
        return [item for item in self.run_slices if item.span.overlaps(span)]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_id": self.source_id,
            "part_name": self.part_name,
            "paragraph_index": self.paragraph_index,
            "visible_text_length": len(self.visible_text),
            "normalized_text": self.normalized_text,
            "text_hash": self.text_hash,
            "structural_fingerprint": self.structural_fingerprint,
            "run_slices": [item.to_dict() for item in self.run_slices],
            "risk_flags": sorted(set(self.risk_flags)),
        }


@dataclass
class FieldInstance:
    field_id: str
    part_name: str
    field_type: str
    instruction: str
    normalized_instruction: str
    depth: int = 0
    begin_index: int | None = None
    separate_index: int | None = None
    end_index: int | None = None
    result_text_hash: str = ""
    simple: bool = False
    broken: bool = False
    risk_flags: list[str] = field(default_factory=list)
    source_id: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class BookmarkInstance:
    name: str
    bookmark_id: str
    part_name: str
    start_index: int
    end_index: int | None = None
    source_id: str = ""
    broken: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class NativeWordInventory:
    schema_version: str = INVENTORY_SCHEMA_VERSION
    source_sha256: str = ""
    tree_hash: str = ""
    template_hash: str = ""
    config_hash: str = ""
    tool_version: str = ""
    rule_version: str = "refinement-rules-v1"
    template_version: str = ""
    execution_environment: Dict[str, Any] = field(default_factory=dict)
    parts: list[Dict[str, Any]] = field(default_factory=list)
    counts: Dict[str, int] = field(default_factory=dict)
    fields: list[FieldInstance] = field(default_factory=list)
    bookmarks: list[BookmarkInstance] = field(default_factory=list)
    paragraph_maps: list[ParagraphTextMap] = field(default_factory=list)
    high_risk_structures: list[Dict[str, Any]] = field(default_factory=list)
    protected_document: bool = False
    signed_document: bool = False
    macro_enabled: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source_sha256": self.source_sha256,
            "tree_hash": self.tree_hash,
            "template_hash": self.template_hash,
            "config_hash": self.config_hash,
            "tool_version": self.tool_version,
            "rule_version": self.rule_version,
            "template_version": self.template_version,
            "execution_environment": dict(sorted(self.execution_environment.items())),
            "parts": sorted(self.parts, key=lambda item: str(item.get("part_name", ""))),
            "counts": dict(sorted(self.counts.items())),
            "fields": [item.to_dict() for item in sorted(self.fields, key=lambda item: item.field_id)],
            "bookmarks": [item.to_dict() for item in sorted(self.bookmarks, key=lambda item: (item.part_name, item.start_index, item.name))],
            "paragraph_maps": [item.to_dict() for item in sorted(self.paragraph_maps, key=lambda item: (item.part_name, item.paragraph_index))],
            "high_risk_structures": sorted(self.high_risk_structures, key=lambda item: (str(item.get("part_name", "")), int(item.get("node_index", -1)), str(item.get("code", "")))),
            "protected_document": self.protected_document,
            "signed_document": self.signed_document,
            "macro_enabled": self.macro_enabled,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "NativeWordInventory":
        paragraph_maps = []
        for payload in data.get("paragraph_maps", []):
            runs = []
            for run in payload.get("run_slices", []):
                nodes = tuple(
                    NodeSlice(
                        node_index=int(node["node_index"]),
                        node_path=str(node["node_path"]),
                        span=TextSpan.from_value(node["span"]),
                        local_start=int(node["local_start"]),
                        local_end=int(node["local_end"]),
                        node_kind=str(node.get("node_kind", "text")),
                        risk_flags=tuple(node.get("risk_flags", [])),
                    )
                    for node in run.get("node_slices", [])
                )
                runs.append(
                    RunSlice(
                        run_index=int(run["run_index"]),
                        span=TextSpan.from_value(run["span"]),
                        local_start=int(run["local_start"]),
                        local_end=int(run["local_end"]),
                        text_hash=str(run["text_hash"]),
                        structural_fingerprint=str(run["structural_fingerprint"]),
                        node_slices=nodes,
                        risk_flags=tuple(run.get("risk_flags", [])),
                    )
                )
            paragraph_maps.append(
                ParagraphTextMap(
                    source_id=str(payload.get("source_id", "")),
                    part_name=str(payload["part_name"]),
                    paragraph_index=int(payload["paragraph_index"]),
                    visible_text="",
                    normalized_text=str(payload.get("normalized_text", "")),
                    text_hash=str(payload.get("text_hash", "")),
                    structural_fingerprint=str(payload.get("structural_fingerprint", "")),
                    run_slices=runs,
                    risk_flags=list(payload.get("risk_flags", [])),
                )
            )
        return cls(
            schema_version=str(data.get("schema_version", INVENTORY_SCHEMA_VERSION)),
            source_sha256=str(data.get("source_sha256", "")),
            tree_hash=str(data.get("tree_hash", "")),
            template_hash=str(data.get("template_hash", "")),
            config_hash=str(data.get("config_hash", "")),
            tool_version=str(data.get("tool_version", "")),
            rule_version=str(data.get("rule_version", "refinement-rules-v1")),
            template_version=str(data.get("template_version", "")),
            execution_environment=dict(data.get("execution_environment", {})),
            parts=[dict(item) for item in data.get("parts", [])],
            counts={str(key): int(value) for key, value in data.get("counts", {}).items()},
            fields=[FieldInstance(**item) for item in data.get("fields", [])],
            bookmarks=[BookmarkInstance(**item) for item in data.get("bookmarks", [])],
            paragraph_maps=paragraph_maps,
            high_risk_structures=[dict(item) for item in data.get("high_risk_structures", [])],
            protected_document=bool(data.get("protected_document", False)),
            signed_document=bool(data.get("signed_document", False)),
            macro_enabled=bool(data.get("macro_enabled", False)),
        )


@dataclass
class ExpectedEffects:
    field_delta: Dict[str, int] = field(default_factory=dict)
    bookmark_delta: int = 0
    paragraph_delta: int = 0
    table_delta: int = 0
    section_delta: int = 0
    relationship_delta: int = 0
    visible_field_result_change_allowed: bool = False
    literal_business_text_change_allowed: bool = False
    media_invariant: bool = True
    relationship_invariant: bool = True
    relationship_changes: list[str] = field(default_factory=list)
    generated_text_classification: str = "none"
    style_changes: list[str] = field(default_factory=list)
    numbering_changes: list[str] = field(default_factory=list)
    enforcement: str = "budget"

    def __post_init__(self) -> None:
        if self.enforcement not in {"budget", "exact"}:
            raise ValueError("Expected effect enforcement must be budget|exact")

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["field_delta"] = dict(sorted(self.field_delta.items()))
        data["style_changes"] = sorted(set(self.style_changes))
        data["numbering_changes"] = sorted(set(self.numbering_changes))
        data["relationship_changes"] = sorted(set(self.relationship_changes))
        return data

    @classmethod
    def from_value(cls, value: "ExpectedEffects | Mapping[str, Any] | None") -> "ExpectedEffects":
        if isinstance(value, cls):
            return value
        return cls(**dict(value or {}))


@dataclass
class ReviewItem:
    review_id: str
    code: str
    severity: str
    message: str
    plugin: str = ""
    source_ids: list[str] = field(default_factory=list)
    target_object_id: str = ""
    rule_id: str = ""
    blocking: bool = False
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RefinementIntent:
    intent_id: str
    plugin: str
    action: str
    domain: str
    target_object_id: str
    source_ids: list[str]
    anchor: str
    text_span: TextSpan | None
    depends_on: list[str]
    preconditions: Dict[str, Any]
    expected_effects: ExpectedEffects
    risk: str
    on_failure: str
    idempotency_key: str
    rollback_group: str
    rule_id: str
    confidence: float
    reason: str
    value: Any = None
    handler: str = ""
    target_node_id: str = ""

    def __post_init__(self) -> None:
        self.text_span = TextSpan.from_value(self.text_span)
        self.expected_effects = ExpectedEffects.from_value(self.expected_effects)
        if self.anchor not in {"before", "after", "inside", "replace_span", "replace_node"}:
            raise ValueError(f"Unsupported refinement anchor: {self.anchor}")
        if not 0.0 <= float(self.confidence) <= 1.0:
            raise ValueError("Intent confidence must be in [0, 1].")
        if not self.expected_effects.to_dict():
            raise ValueError("Every intent must declare expected effects.")

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["text_span"] = self.text_span.to_dict() if self.text_span else None
        data["expected_effects"] = self.expected_effects.to_dict()
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "RefinementIntent":
        return cls(**dict(data))


@dataclass
class FeatureFindings:
    plugin: str
    facts: list[Dict[str, Any]] = field(default_factory=list)
    review_items: list[ReviewItem] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)


@dataclass
class FeaturePlan:
    plugin: str
    intents: list[RefinementIntent] = field(default_factory=list)
    review_items: list[ReviewItem] = field(default_factory=list)
    required_semantic_roles: set[str] = field(default_factory=set)
    required_capabilities: set[str] = field(default_factory=set)
    generated_artifacts: set[str] = field(default_factory=set)


@dataclass
class RefinementPlan:
    schema_version: str = PLAN_SCHEMA_VERSION
    source_sha256: str = ""
    tree_hash: str = ""
    template_hash: str = ""
    config_hash: str = ""
    tool_version: str = ""
    rule_version: str = "refinement-rules-v1"
    template_version: str = ""
    execution_environment: Dict[str, Any] = field(default_factory=dict)
    enabled_plugins: list[str] = field(default_factory=list)
    required_semantic_roles: list[str] = field(default_factory=list)
    required_capabilities: list[str] = field(default_factory=list)
    generated_artifacts: list[str] = field(default_factory=list)
    fail_on_unplanned_change: bool = True
    quality_policy: Dict[str, Any] = field(default_factory=dict)
    fallback_styles: Dict[str, Any] = field(default_factory=dict)
    intents: list[RefinementIntent] = field(default_factory=list)
    review_items: list[ReviewItem] = field(default_factory=list)
    status: str = "planned"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source_sha256": self.source_sha256,
            "tree_hash": self.tree_hash,
            "template_hash": self.template_hash,
            "config_hash": self.config_hash,
            "tool_version": self.tool_version,
            "rule_version": self.rule_version,
            "template_version": self.template_version,
            "execution_environment": dict(sorted(self.execution_environment.items())),
            "enabled_plugins": sorted(set(self.enabled_plugins)),
            "required_semantic_roles": sorted(set(self.required_semantic_roles)),
            "required_capabilities": sorted(set(self.required_capabilities)),
            "generated_artifacts": sorted(set(self.generated_artifacts)),
            "fail_on_unplanned_change": self.fail_on_unplanned_change,
            "quality_policy": dict(sorted(self.quality_policy.items())),
            "fallback_styles": {key: self.fallback_styles[key] for key in sorted(self.fallback_styles)},
            "intents": [item.to_dict() for item in sorted(self.intents, key=lambda item: item.intent_id)],
            "review_items": [item.to_dict() for item in sorted(self.review_items, key=lambda item: item.review_id)],
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "RefinementPlan":
        payload = dict(data)
        payload["intents"] = [RefinementIntent.from_dict(item) for item in payload.get("intents", [])]
        payload["review_items"] = [ReviewItem(**item) for item in payload.get("review_items", [])]
        return cls(**payload)

    def validate(self) -> list[Dict[str, Any]]:
        issues: list[Dict[str, Any]] = []
        ids = [item.intent_id for item in self.intents]
        if len(ids) != len(set(ids)):
            issues.append({"code": "duplicate_intent_id", "severity": "error"})
        id_set = set(ids)
        for intent in self.intents:
            missing = sorted(set(intent.depends_on) - id_set)
            if missing:
                issues.append({"code": "missing_intent_dependency", "intent_id": intent.intent_id, "missing": missing, "severity": "error"})
            if not intent.idempotency_key or not intent.rollback_group:
                issues.append({"code": "intent_transaction_metadata_missing", "intent_id": intent.intent_id, "severity": "error"})
        return issues


def aggregate_expected_effects(intents: Iterable[RefinementIntent]) -> ExpectedEffects:
    result = ExpectedEffects()
    result.media_invariant = True
    result.relationship_invariant = True
    for intent in intents:
        effect = intent.expected_effects
        for field_type, delta in effect.field_delta.items():
            result.field_delta[field_type] = result.field_delta.get(field_type, 0) + int(delta)
        result.bookmark_delta += effect.bookmark_delta
        result.paragraph_delta += effect.paragraph_delta
        result.table_delta += effect.table_delta
        result.section_delta += effect.section_delta
        result.relationship_delta += effect.relationship_delta
        result.visible_field_result_change_allowed |= effect.visible_field_result_change_allowed
        result.literal_business_text_change_allowed |= effect.literal_business_text_change_allowed
        result.media_invariant &= effect.media_invariant
        result.relationship_invariant &= effect.relationship_invariant
        result.style_changes.extend(effect.style_changes)
        result.numbering_changes.extend(effect.numbering_changes)
        result.relationship_changes.extend(effect.relationship_changes)
    return result
