from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
from typing import Any, Mapping


@dataclass(frozen=True)
class CapabilityManifest:
    capability_id: str
    title: str
    plugin_names: tuple[str, ...]
    allowed_operations: tuple[str, ...]
    config_schema: dict[str, Any]
    reads: tuple[str, ...] = ("document_facts", "semantic_decisions")
    writes: tuple[str, ...] = ("word/document.xml", "word/styles.xml")
    dependencies: tuple[str, ...] = ()
    conflicts: tuple[str, ...] = ()
    required_semantics: tuple[str, ...] = ("block_role",)
    validators: tuple[str, ...] = ("ooxml-write-scope", "authored-content-invariant", "protected-semantics-invariant")
    risk: str = "medium"
    version: str = "1.0.0"
    schema_version: str = "capability-manifest-v1"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "id": self.capability_id,
            "version": self.version,
            "title": self.title,
            "plugins": list(self.plugin_names),
            "allowed_operations": list(self.allowed_operations),
            "config_schema": deepcopy(self.config_schema),
            "reads": list(self.reads),
            "writes": list(self.writes),
            "dependencies": list(self.dependencies),
            "conflicts": list(self.conflicts),
            "required_semantics": list(self.required_semantics),
            "validators": list(self.validators),
            "risk": self.risk,
        }


_BOOLEAN = {"type": "boolean"}
CAPABILITY_MANIFESTS: dict[str, CapabilityManifest] = {
    "heading_style": CapabilityManifest(
        "heading_style", "标题样式", (),
        ("apply_paragraph_style", "clear_direct_formatting", "suppress_style_numbering", "set_keep_with_next", "set_keep_together", "set_page_break_before"),
        {"type": "object", "additionalProperties": False, "properties": {}},
    ),
    "paragraph_style": CapabilityManifest(
        "paragraph_style", "正文样式", ("paragraph_types", "typography"),
        ("apply_paragraph_style", "clear_direct_formatting", "set_alignment", "set_keep_together"),
        {"type": "object", "additionalProperties": False, "properties": {}},
    ),
    "table_style": CapabilityManifest(
        "table_style", "表格", ("table",),
        ("apply_table_style", "table.format", "repeat_table_header", "set_keep_together", "micro.apply_table_profile"),
        {
            "type": "object", "additionalProperties": False,
            "properties": {
                "preset": {"type": "string"},
                "width_policy": {"enum": ["preserve", "measure"]},
                "repeat_header": _BOOLEAN,
                "row_break_policy": {"enum": ["auto", "allow", "avoid", "preserve"]},
                "wide_table_policy": {"enum": ["preserve", "landscape_section", "review"]},
                "object_overrides": {"type": "object"},
            },
        },
    ),
    "image_layout": CapabilityManifest(
        "image_layout", "图片", ("image",),
        ("preserve_object", "image.fit", "resize_images", "set_alignment", "set_keep_with_next"),
        {
            "type": "object", "additionalProperties": False,
            "properties": {
                "alignment": {"enum": ["preserve", "left", "center", "right"]},
                "max_width_inches": {"type": "number", "exclusiveMinimum": 0},
                "preserve_aspect_ratio": _BOOLEAN,
                "min_effective_dpi": {"type": "integer", "minimum": 1},
                "resize_enabled": _BOOLEAN,
                "object_overrides": {"type": "object"},
            },
        },
    ),
    "caption_style": CapabilityManifest(
        "caption_style", "题注样式与位置", (),
        ("apply_paragraph_style", "set_keep_with_next"),
        {
            "type": "object", "additionalProperties": False,
            "properties": {
                "figure_position": {"enum": ["above", "below"]},
                "table_position": {"enum": ["above", "below"]},
                "binding_threshold": {"type": "number", "minimum": 0, "maximum": 1},
                "object_overrides": {"type": "object"},
            },
        },
    ),
    "caption_numbering": CapabilityManifest(
        "caption_numbering", "题注自动编号", ("caption",),
        ("field.create_seq", "field.create_ref", "text.replace_span", "bookmark.add"),
        {"type": "object", "additionalProperties": False, "properties": {}},
        required_semantics=("caption_role", "caption_target_relation"),
        risk="high",
    ),
}


def list_capabilities() -> list[dict[str, Any]]:
    return [CAPABILITY_MANIFESTS[key].to_dict() for key in sorted(CAPABILITY_MANIFESTS)]


def validate_capability_selection(capabilities: list[str], config: Mapping[str, Mapping[str, Any]]) -> None:
    unknown = sorted(set(capabilities) - set(CAPABILITY_MANIFESTS))
    if unknown:
        raise ValueError(f"Unknown capabilities: {unknown}")
    unselected_config = sorted(set(config) - set(capabilities))
    if unselected_config:
        raise ValueError(f"Configuration was supplied for unselected capabilities: {unselected_config}")
    for capability_id, values in config.items():
        if not isinstance(values, Mapping):
            raise ValueError(f"{capability_id} configuration must be an object")
        schema = CAPABILITY_MANIFESTS[capability_id].config_schema
        allowed = set(schema.get("properties", {}))
        extra = sorted(set(values) - allowed)
        if extra:
            raise ValueError(f"Unsupported {capability_id} settings: {extra}")
        for key, value in values.items():
            if key == "object_overrides":
                if not isinstance(value, Mapping) or any(not isinstance(item, Mapping) for item in value.values()):
                    raise ValueError(f"{capability_id}.object_overrides must map source IDs to configuration objects")
                nested_schema = {name: item for name, item in schema.get("properties", {}).items() if name != "object_overrides"}
                for source_id, override in value.items():
                    unknown_override = sorted(set(override) - set(nested_schema))
                    if unknown_override:
                        raise ValueError(f"Unsupported {capability_id} override settings for {source_id}: {unknown_override}")
                    for nested_key, nested_value in override.items():
                        _validate_schema_value(f"{capability_id}.object_overrides.{source_id}.{nested_key}", nested_value, nested_schema[nested_key])
                continue
            _validate_schema_value(f"{capability_id}.{key}", value, schema["properties"][key])


def _validate_schema_value(path: str, value: Any, schema: Mapping[str, Any]) -> None:
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{path} must be one of {schema['enum']}")
    value_type = schema.get("type")
    valid = True
    if value_type == "boolean":
        valid = isinstance(value, bool)
    elif value_type == "string":
        valid = isinstance(value, str)
    elif value_type == "number":
        valid = isinstance(value, (int, float)) and not isinstance(value, bool)
    elif value_type == "integer":
        valid = isinstance(value, int) and not isinstance(value, bool)
    elif value_type == "object":
        valid = isinstance(value, Mapping)
    if not valid:
        raise ValueError(f"{path} has invalid type; expected {value_type}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            raise ValueError(f"{path} must be >= {schema['minimum']}")
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            raise ValueError(f"{path} must be > {schema['exclusiveMinimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            raise ValueError(f"{path} must be <= {schema['maximum']}")


def node_capability(node_type: str, semantic_role: str) -> str | None:
    if node_type in {"document_title", "heading"} or semantic_role == "document_title" or semantic_role.startswith("heading."):
        return "heading_style"
    if node_type == "table" or semantic_role in {"table", "table.normal"}:
        return "table_style"
    if node_type == "caption" or semantic_role.startswith("caption."):
        return "caption_style"
    if node_type == "figure" or semantic_role in {"figure", "figure.container"}:
        return "image_layout"
    if node_type == "paragraph" or semantic_role == "paragraph.normal":
        return "paragraph_style"
    return None


def plugin_capability(plugin_name: str, action: str | None = None) -> str | None:
    for capability in CAPABILITY_MANIFESTS.values():
        if plugin_name in capability.plugin_names and (action is None or action in capability.allowed_operations):
            return capability.capability_id
    return None


def validate_refinement_scope(plan: Any, selected: set[str]) -> list[dict[str, Any]]:
    if not selected:
        return []
    issues: list[dict[str, Any]] = []
    for intent in plan.intents:
        if intent.plugin == "object_identity":
            continue
        capability_id = plugin_capability(intent.plugin, intent.action)
        if capability_id is None or capability_id not in selected:
            issues.append({
                "code": "CAPABILITY_SCOPE_VIOLATION",
                "intent_id": intent.intent_id,
                "plugin": intent.plugin,
                "action": intent.action,
                "capability": capability_id,
            })
            continue
        manifest = CAPABILITY_MANIFESTS[capability_id]
        if intent.action not in manifest.allowed_operations:
            issues.append({
                "code": "CAPABILITY_OPERATION_NOT_ALLOWED",
                "intent_id": intent.intent_id,
                "plugin": intent.plugin,
                "action": intent.action,
                "capability": capability_id,
            })
    return issues


def apply_object_overrides(plan: Any, config: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Apply source-ID scoped parameters to already authorized deterministic intents."""

    applied: list[dict[str, Any]] = []
    for intent in plan.intents:
        capability_id = plugin_capability(intent.plugin, intent.action)
        if capability_id is None:
            continue
        overrides = config.get(capability_id, {}).get("object_overrides", {})
        if not isinstance(overrides, Mapping):
            continue
        keys = [*intent.source_ids, intent.target_object_id]
        selected_override = next((overrides[key] for key in keys if key and key in overrides), None)
        if not isinstance(selected_override, Mapping):
            continue
        allowed = set(CAPABILITY_MANIFESTS[capability_id].config_schema.get("properties", {})) - {"object_overrides"}
        unknown = sorted(set(selected_override) - allowed)
        if unknown:
            raise ValueError(f"Unsupported {capability_id} object override settings: {unknown}")
        value = dict(intent.value) if isinstance(intent.value, Mapping) else {}
        value.update(dict(selected_override))
        intent.value = value
        marker = json.dumps(selected_override, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        intent.idempotency_key = hashlib.sha256(f"{intent.idempotency_key}|{marker}".encode("utf-8")).hexdigest()
        intent.reason = f"{intent.reason};object_override"
        applied.append({
            "intent_id": intent.intent_id,
            "capability": capability_id,
            "source_ids": list(intent.source_ids),
            "keys": sorted(selected_override),
        })
    return applied


def refinement_payload_for(capabilities: list[str], config: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    selected = set(capabilities)
    payload: dict[str, Any] = {
        "enabled": True,
        "mode": "apply",
        "strict": True,
        "scope_policy": "strict-selected",
        "selected_capabilities": sorted(selected),
        "heading_numbering": {"enabled": False},
        "caption": {"enabled": "caption_numbering" in selected, "upgrade_manual": "caption_numbering" in selected},
        "cross_reference": {"enabled": False},
        "toc": {"enabled": False},
        "section": {"enabled": False},
        "table": {"enabled": "table_style" in selected},
        "image": {"enabled": "image_layout" in selected},
        "formula": {"enabled": False},
        "typography": {"enabled": False},
        "micro_typography": {"enabled": False},
        "front_matter": {"enabled": False},
        "header_footer": {"enabled": False},
        "list_formatting": {"enabled": False},
        "paragraph_types": {"enabled": False},
        "footnote_endnote": {"enabled": False},
        "appendix": {"enabled": False},
        "bibliography": {"enabled": False},
        "technical_content": {"enabled": False},
        "field_update": {"backend": "update_on_open", "fallback": "none", "require_fresh_results": False, "export_pdf": False},
        "quality": {"render_pdf": False, "visual_regression": False},
    }
    table = dict(config.get("table_style", {}))
    table.pop("object_overrides", None)
    payload["table"].update(table)
    image = dict(config.get("image_layout", {}))
    image.pop("object_overrides", None)
    resize_enabled = bool(image.pop("resize_enabled", False))
    payload["image"].update(image)
    if not resize_enabled:
        payload["image"]["max_width_inches"] = 1000.0
    caption = dict(config.get("caption_style", {}))
    caption.pop("object_overrides", None)
    caption.pop("binding_threshold", None)
    payload["caption"].update(caption)
    return payload
