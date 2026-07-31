from __future__ import annotations

from typing import Any, Mapping

from document_engine.utils.hashing import canonical_hash

from .contracts import ContextPath, LanguageSpan, ResolvedTextPolicy
from .profiles import merge_profiles


class TextPolicyResolver:
    """Resolve properties independently and retain a source trace per property."""

    def __init__(self, config: Mapping[str, Any]) -> None:
        self.config = dict(config)
        self._cache: dict[str, ResolvedTextPolicy] = {}

    def resolve(self, context: ContextPath, span: LanguageSpan) -> ResolvedTextPolicy:
        key = canonical_hash({"context": context.to_dict(), "span": span.to_dict(), "config": self.config})
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        layers: list[tuple[str, Mapping[str, Any]]] = [("engine_safe_default", {})]
        for name, profile in sorted(dict(self.config.get("language_profiles", {})).items()):
            scripts = {str(value) for value in profile.get("scripts", [])}
            tokens = {str(value) for value in profile.get("token_types", [])}
            if (scripts and span.script in scripts) or (tokens and span.token_type in tokens):
                layers.append((f"language_profile:{name}", profile))
        table_defaults = self.config.get("table_defaults", {})
        if (
            isinstance(table_defaults, Mapping)
            and bool(table_defaults.get("enabled", False))
            and context.container_type == "table_cell"
        ):
            layers.append(("table_defaults:base", table_defaults))
            section = "header" if context.semantic_role == "table.header" else "body"
            section_profile = table_defaults.get(section, {})
            if isinstance(section_profile, Mapping):
                layers.append((f"table_defaults:{section}", section_profile))
        for name, profile in sorted(dict(self.config.get("location_profiles", {})).items()):
            if _location_matches(profile, context):
                layers.append((f"location_profile:{name}", profile))
        matching_rules = []
        for rule in self.config.get("rules", []):
            if _selector_matches(dict(rule.get("when", {})), context, span):
                matching_rules.append(rule)
        for rule in sorted(matching_rules, key=lambda item: (int(item.get("priority", 0)), str(item.get("rule_id", "")))):
            layers.append((f"rule:{rule.get('rule_id', 'unnamed')}", dict(rule.get("action", {}))))
        for override in self.config.get("overrides", []):
            target = dict(override.get("target", {}))
            if target.get("object_id") == context.object_id:
                layers.append((f"override:{context.object_id}", override))
        properties: dict[str, Any] = {}
        trace: dict[str, list[str]] = {}
        allow_normalization = True
        preserve_business = bool(self.config.get("preserve_business_content", True))
        for source, layer in layers:
            flattened = _policy_properties(layer)
            for prop, value in flattened.items():
                properties[prop] = value
                trace.setdefault(prop, []).append(source)
            if "allow_text_normalization" in layer:
                allow_normalization = bool(layer["allow_text_normalization"])
            if bool(layer.get("preserve_text", False)):
                allow_normalization = False
        if span.protected:
            allow_normalization = False
            trace.setdefault("allow_text_normalization", []).append("protected_span")
        payload = {
            "object_id": context.object_id,
            "span_id": span.span_id,
            "properties": properties,
            "trace": trace,
            "allow_text_normalization": allow_normalization,
            "preserve_business_content": preserve_business,
        }
        policy_hash = canonical_hash(payload)
        result = ResolvedTextPolicy(
            policy_id=f"policy_{policy_hash.split(':', 1)[1][:20]}",
            object_id=context.object_id,
            span_id=span.span_id,
            properties=properties,
            resolution_trace={key: tuple(value) for key, value in trace.items()},
            allow_text_normalization=allow_normalization,
            preserve_business_content=preserve_business,
            policy_hash=policy_hash,
        )
        self._cache[key] = result
        return result


def _policy_properties(layer: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    fonts = dict(layer.get("fonts", {}))
    for slot in ("ascii", "hAnsi", "eastAsia", "cs"):
        if fonts.get(slot):
            result[f"font.{slot}"] = str(fonts[slot])
    language = dict(layer.get("lang", {}))
    for slot in ("val", "eastAsia", "bidi"):
        if language.get(slot):
            result[f"lang.{slot}"] = str(language[slot])
    direct = {
        "font_size_pt": "font.size_pt", "bold": "font.bold", "italic": "font.italic",
        "character_spacing_pt": "spacing.pt", "scale_percent": "scale.percent",
        "no_break": "layout.no_break", "east_asian_layout": "layout.east_asian",
    }
    for source, target in direct.items():
        if source in layer:
            result[target] = layer[source]
    return result


def _location_matches(profile: Mapping[str, Any], context: ContextPath) -> bool:
    if profile.get("container") and profile["container"] != context.container_type:
        return False
    parts = {str(value) for value in profile.get("parts", [])}
    if parts and context.part not in parts:
        return False
    roles = {str(value) for value in profile.get("roles", [])}
    if roles and context.semantic_role not in roles:
        return False
    prefixes = tuple(str(value) for value in profile.get("role_prefixes", []))
    if prefixes and not str(context.semantic_role or "").startswith(prefixes):
        return False
    return bool(profile.get("container") or parts or roles or prefixes)


def _selector_matches(selector: Mapping[str, Any], context: ContextPath, span: LanguageSpan) -> bool:
    if selector.get("role") and selector["role"] != context.semantic_role:
        return False
    if selector.get("container") and selector["container"] != context.container_type:
        return False
    if selector.get("script") and selector["script"] != span.script:
        return False
    if selector.get("token_type") and selector["token_type"] != span.token_type:
        return False
    return True
