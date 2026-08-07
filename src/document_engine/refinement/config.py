from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Mapping

import yaml

from .micro_typography.configuration import resolve_micro_typography_config
from .micro_typography.profiles import default_micro_typography_config


@dataclass
class RefinementConfig:
    enabled: bool = True
    mode: str = "apply"
    strict: bool = True
    fail_on_unplanned_change: bool = True
    native_inventory: Dict[str, Any] = field(default_factory=lambda: {
        "scan_headers_footers": True,
        "scan_footnotes_endnotes": True,
        "reject_broken_nested_fields": True,
    })
    heading_numbering: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": False,
        "scheme": "chapter_decimal",
        "appendix_scheme": "alpha_decimal",
        "remove_manual_numbering": "safe_only",
    })
    caption: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": False,
        "upgrade_manual": True,
        "figure_position": "below",
        "table_position": "above",
        "numbering": "chapter",
        "separator": "-",
        "unresolved_action": "review",
    })
    cross_reference: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": False,
        "replace_manual_number": True,
        "hyperlink": True,
        "enable_pageref": True,
        "unresolved_action": "review",
    })
    toc: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": False,
        "insert_if_missing": True,
        "existing_policy": "update",
        "levels": [1, 3],
        "hyperlinks": True,
        "show_page_numbers": True,
        "insertion_anchor": "auto",
    })
    section: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": False,
        "wide_table_landscape": False,
        "front_matter_roman_pages": False,
        "body_page_start": 1,
    })
    table: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": True,
        "width_policy": "preserve",
        "repeat_header": True,
        "row_break_policy": "auto",
        "long_row_character_threshold": 320,
        "wide_table_policy": "preserve",
    })
    image: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": True,
        "preserve_aspect_ratio": True,
        "max_width_inches": 6.0,
        "floating_policy": "preserve",
        "min_effective_dpi": 150,
        "low_dpi_action": "review",
    })
    formula: Dict[str, Any] = field(default_factory=lambda: {"enabled": False, "numbering": "chapter"})
    typography: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": False,
        "auto_fix": True,
        "normalization_rule_pack": "zh_company_report",
        "semantic_rules": "review",
    })
    micro_typography: Dict[str, Any] = field(default_factory=default_micro_typography_config)
    front_matter: Dict[str, Any] = field(default_factory=lambda: {"enabled": False, "metadata": {}})
    header_footer: Dict[str, Any] = field(default_factory=lambda: {"enabled": False})
    list_formatting: Dict[str, Any] = field(default_factory=lambda: {"enabled": False})
    paragraph_types: Dict[str, Any] = field(default_factory=lambda: {"enabled": False})
    footnote_endnote: Dict[str, Any] = field(default_factory=lambda: {"enabled": False})
    appendix: Dict[str, Any] = field(default_factory=lambda: {"enabled": False, "include_in_toc": True, "page_break_before": True})
    bibliography: Dict[str, Any] = field(default_factory=lambda: {"enabled": False, "style": "preserve"})
    field_update: Dict[str, Any] = field(default_factory=lambda: {
        "backend": "none",
        "fallback": "none",
        "require_fresh_results": False,
        "timeout_seconds": 120,
        "export_pdf": False,
    })
    quality: Dict[str, Any] = field(default_factory=lambda: {
        "fail_on_broken_reference": True,
        "fail_on_duplicate_bookmark": True,
        "fail_on_field_error_text": True,
        "fail_on_package_damage": True,
        "render_pdf": False,
        "visual_regression": False,
    })
    retain_failure_snapshot: bool = False

    def validate(self) -> None:
        if self.mode not in {"apply", "dry_run", "audit_only"}:
            raise ValueError(f"Unsupported refinement mode: {self.mode}")
        field_backend = str(self.field_update.get("backend", "auto"))
        if field_backend not in {"auto", "word_com", "libreoffice", "update_on_open", "none"}:
            raise ValueError(f"Unsupported field update backend: {field_backend}")
        fallback = str(self.field_update.get("fallback", "update_on_open"))
        if fallback not in {"word_com", "libreoffice", "update_on_open", "none"}:
            raise ValueError(f"Unsupported field update fallback: {fallback}")
        levels = self.toc.get("levels", [1, 3])
        if not isinstance(levels, list) or len(levels) != 2 or not 1 <= int(levels[0]) <= int(levels[1]) <= 9:
            raise ValueError("refinement.toc.levels must be [start, end] within 1..9")
        if int(self.field_update.get("timeout_seconds", 0)) <= 0:
            raise ValueError("refinement.field_update.timeout_seconds must be positive")
        for section in self.plugin_sections():
            payload = getattr(self, section)
            if not isinstance(payload, dict) or "enabled" not in payload:
                raise ValueError(f"refinement.{section} must be an object with enabled")
        self.micro_typography = resolve_micro_typography_config(self.micro_typography, strict=self.strict)

    @staticmethod
    def plugin_sections() -> tuple[str, ...]:
        return (
            "heading_numbering", "caption", "cross_reference", "toc", "section", "table", "image",
            "formula", "typography", "front_matter", "header_footer", "list_formatting", "paragraph_types",
            "footnote_endnote", "appendix", "bibliography", "micro_typography",
        )

    def plugin_enabled(self, name: str) -> bool:
        section = getattr(self, name, None)
        return self.enabled and isinstance(section, dict) and bool(section.get("enabled", False))

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None, *, strict: bool | None = None) -> "RefinementConfig":
        payload = dict(data or {})
        if "refinement" in payload and isinstance(payload["refinement"], Mapping):
            payload = dict(payload["refinement"])
        allowed = set(cls.__dataclass_fields__)
        effective_strict = bool(payload.get("strict", True) if strict is None else strict)
        unknown = sorted(set(payload) - allowed)
        if unknown and effective_strict:
            raise ValueError(f"Unknown refinement configuration keys: {unknown}")
        defaults = cls().to_dict()
        merged = _deep_merge(defaults, {key: value for key, value in payload.items() if key in allowed})
        result = cls(**merged)
        result.validate()
        return result

    @classmethod
    def load(cls, path: str | Path, *, strict: bool | None = None) -> "RefinementConfig":
        payload = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        if not isinstance(payload, Mapping):
            raise ValueError("Refinement profile must contain a YAML/JSON object.")
        return cls.from_dict(payload, strict=strict)


def resolve_refinement_config(
    *,
    explicit: Mapping[str, Any] | None = None,
    template: Mapping[str, Any] | None = None,
    genre_rules: Mapping[str, Any] | None = None,
    company_rules: Mapping[str, Any] | None = None,
    legacy_default_enabled: bool = False,
) -> RefinementConfig:
    """Resolve documented precedence: explicit > template > genre > company > engine."""

    payload = RefinementConfig().to_dict()
    if not legacy_default_enabled and not any((explicit, template, genre_rules, company_rules)):
        payload["enabled"] = False
        payload["field_update"]["require_fresh_results"] = False
    for layer in (company_rules, genre_rules, template, explicit):
        if layer:
            value = layer.get("refinement", layer) if isinstance(layer, Mapping) else layer
            payload = _deep_merge(payload, dict(value))
    return RefinementConfig.from_dict(payload)


def _deep_merge(base: Mapping[str, Any], overlay: Mapping[str, Any]) -> Dict[str, Any]:
    result = deepcopy(dict(base))
    for key, value in overlay.items():
        if isinstance(value, Mapping) and isinstance(result.get(key), Mapping):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result
