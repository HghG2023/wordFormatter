from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Mapping

import yaml

from .micro_typography.configuration import resolve_micro_typography_config
from .micro_typography.profiles import default_micro_typography_config
from .detail_profiles import (
    default_caption_profiles,
    default_heading_numbering_fallback,
    default_image_presets,
    default_style_fallbacks,
    default_table_presets,
    default_toc_style_roles,
    merge_named_preset,
    validate_style_fallbacks,
)


_TABLE_PROFILE_KEYS = {
    "style_name", "repeat_header", "fonts", "languages", "font_size_pt",
    "format_protected_text", "horizontal_alignment", "vertical_alignment",
    "indentation_pt", "paragraph_spacing_pt", "line_spacing", "clear_tab_stops",
    "cell_margins_twips", "row_break_policy", "long_row_character_threshold",
    "border_preset", "header", "body", "cleanup",
}
_IMAGE_PROFILE_KEYS = {
    "alignment", "space_before_pt", "space_after_pt", "keep_with_next",
    "paragraph_height_policy",
}
_PAPER_SIZES_TWIPS = {
    "A4": (11906, 16838),
    "Letter": (12240, 15840),
    "Legal": (12240, 20160),
}


def default_refinement_micro_typography_config() -> Dict[str, Any]:
    """Return the conservative micro layer used after refinement is opted in."""

    result = default_micro_typography_config()
    result["enabled"] = True
    return result


@dataclass
class RefinementConfig:
    enabled: bool = True
    mode: str = "apply"
    strict: bool = True
    scope_policy: str = "legacy-all"
    selected_capabilities: list[str] = field(default_factory=list)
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
        "fallback": default_heading_numbering_fallback(),
    })
    caption: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": False,
        "upgrade_manual": True,
        "rewrite_label": False,
        "figure_position": "below",
        "table_position": "above",
        "numbering": "chapter",
        "separator": "-",
        "unresolved_action": "review",
        "profiles": default_caption_profiles(),
        "style_source": "template_or_fallback",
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
        "page_break_before": True,
        "heading_style_role": "toc.heading",
        "level_style_roles": default_toc_style_roles(),
        "style_source": "template_or_fallback",
    })
    section: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": False,
        "wide_table_landscape": False,
        "front_matter_roman_pages": False,
        "body_page_start": 1,
        "body_start_anchor": "auto",
        "body_section_break": "next_page",
        "page_numbering": {
            "enabled": False,
            "cover": {"component_id": "cover", "visible": False},
            "front_matter": {"format": "lowerRoman", "start": 1, "visible": True},
            "body": {"format": "decimal", "start": 1, "visible": True},
        },
        "page_setup": {
            "enabled": False,
            "apply_to": "all",
            "paper": "A4",
            "orientation": "portrait",
            "width_twips": 11906,
            "height_twips": 16838,
            "margin_top_twips": 1440,
            "margin_bottom_twips": 1440,
            "margin_left_twips": 1800,
            "margin_right_twips": 1800,
            "header_distance_twips": 720,
            "footer_distance_twips": 720,
            "gutter_twips": 0,
            "columns": 1,
        },
        "breaks": [],
    })
    table: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": True,
        "width_policy": "preserve",
        "repeat_header": True,
        "row_break_policy": "auto",
        "long_row_character_threshold": 320,
        "wide_table_policy": "preserve",
        "preset": "company",
        "presets": default_table_presets(),
    })
    image: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": True,
        "preserve_aspect_ratio": True,
        "max_width_inches": 6.0,
        "floating_policy": "preserve",
        "min_effective_dpi": 150,
        "low_dpi_action": "review",
        "paragraph_height_policy": "release_exact_for_inline",
        "preset": "document",
        "presets": default_image_presets(),
    })
    formula: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": False, "numbering": "chapter", "style_source": "template_or_fallback",
        "style_role": "formula.normal", "alignment": "center", "keep_together": True,
        "hide_legacy_mathtype_control_fields": True,
    })
    typography: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": False,
        "auto_fix": True,
        "normalization_rule_pack": "zh_company_report",
        "semantic_rules": "review",
    })
    micro_typography: Dict[str, Any] = field(default_factory=default_refinement_micro_typography_config)
    style_fallbacks: Dict[str, Any] = field(default_factory=default_style_fallbacks)
    front_matter: Dict[str, Any] = field(default_factory=lambda: {"enabled": False, "metadata": {}, "components": []})
    header_footer: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": False,
        "different_first_page": None,
        "different_odd_even": None,
        "link_to_previous": "preserve",
        "replace_content": False,
        "patterns": {},
        "section_overrides": [],
        "page_number_pattern": None,
    })
    list_formatting: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": False,
        "template_first": True,
        "fallback": {
            "start": 1, "number_format": "bullet", "level_text": "•", "suffix": "tab",
            "left_twips": 720, "hanging_twips": 360, "tab_twips": 720,
        },
    })
    paragraph_types: Dict[str, Any] = field(default_factory=lambda: {"enabled": False})
    footnote_endnote: Dict[str, Any] = field(default_factory=lambda: {"enabled": False})
    appendix: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": False, "include_in_toc": True, "page_break_before": True,
        "style_role": "appendix.heading", "template_first": True,
        "fallback_numbering": {"number_format": "upperLetter", "level_text": "附录 %1", "suffix": "space"},
    })
    bibliography: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": False, "style": "preserve", "style_role": "bibliography.entry",
        "hanging_indent_inches": 0.25,
    })
    technical_content: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": False,
        "code": {"enabled": True, "style_role": "paragraph.code", "preserve_whitespace": True},
        "units": {"enabled": True, "normalize_text": False, "font": {}},
        "symbols": {"enabled": True, "normalize_text": False, "fonts": {"ascii": "Cambria Math", "hAnsi": "Cambria Math"}},
        "formula": {"preserve_omml": True},
    })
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
        for name in ("enabled", "strict", "fail_on_unplanned_change", "retain_failure_snapshot"):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"refinement.{name} must be boolean")
        if self.mode not in {"apply", "dry_run", "audit_only"}:
            raise ValueError(f"Unsupported refinement mode: {self.mode}")
        if self.scope_policy not in {"legacy-all", "strict-selected"}:
            raise ValueError(f"Unsupported refinement scope_policy: {self.scope_policy}")
        if not isinstance(self.selected_capabilities, list) or len(self.selected_capabilities) != len(set(self.selected_capabilities)):
            raise ValueError("refinement.selected_capabilities must be a unique list")
        for name in ("native_inventory", "field_update", "quality"):
            if not isinstance(getattr(self, name), dict):
                raise ValueError(f"refinement.{name} must be an object")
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
        if (
            "word_com" in {field_backend, fallback}
            and int(self.field_update.get("timeout_seconds", 0)) > 180
        ):
            raise ValueError("refinement.field_update.timeout_seconds must not exceed 180 for Word COM")
        for section in self.plugin_sections():
            payload = getattr(self, section)
            if not isinstance(payload, dict) or "enabled" not in payload:
                raise ValueError(f"refinement.{section} must be an object with enabled")
            if not isinstance(payload["enabled"], bool):
                raise ValueError(f"refinement.{section}.enabled must be boolean")
        if self.strict:
            _validate_feature_keys(self)
        if self.caption.get("unresolved_action", "review") not in {"review", "block", "preserve"}:
            raise ValueError("refinement.caption.unresolved_action must be review|block|preserve")
        if self.heading_numbering.get("remove_manual_numbering", "safe_only") not in {"safe_only", "preserve"}:
            raise ValueError("refinement.heading_numbering.remove_manual_numbering must be safe_only|preserve")
        if self.cross_reference.get("unresolved_action", "review") not in {"review", "block", "preserve"}:
            raise ValueError("refinement.cross_reference.unresolved_action must be review|block|preserve")
        if self.toc.get("existing_policy", "update") not in {"update", "preserve"}:
            raise ValueError("refinement.toc.existing_policy must be update|preserve")
        if not str(self.toc.get("insertion_anchor", "auto")):
            raise ValueError("refinement.toc.insertion_anchor must be auto|body_start|a source id")
        for name, value in (
            ("caption", self.caption.get("style_source", "template_or_fallback")),
            ("toc", self.toc.get("style_source", "template_or_fallback")),
            ("formula", self.formula.get("style_source", "template_or_fallback")),
        ):
            if value != "template_or_fallback":
                raise ValueError(f"refinement.{name}.style_source must be template_or_fallback")
        if self.table.get("width_policy", "preserve") not in {"preserve", "measure"}:
            raise ValueError("refinement.table.width_policy must be preserve|measure")
        if self.table.get("row_break_policy", "auto") not in {"auto", "allow", "avoid", "preserve"}:
            raise ValueError("refinement.table.row_break_policy must be auto|allow|avoid|preserve")
        if self.image.get("floating_policy", "preserve") != "preserve":
            raise ValueError("refinement.image.floating_policy currently supports only preserve")
        if self.image.get("low_dpi_action", "review") not in {"review", "block", "ignore"}:
            raise ValueError("refinement.image.low_dpi_action must be review|block|ignore")
        if self.image.get("paragraph_height_policy", "release_exact_for_inline") not in {"preserve", "release_exact_for_inline"}:
            raise ValueError("refinement.image.paragraph_height_policy must be preserve|release_exact_for_inline")
        if float(self.image.get("max_width_inches", 0)) <= 0:
            raise ValueError("refinement.image.max_width_inches must be positive")
        if int(self.image.get("min_effective_dpi", 0)) <= 0:
            raise ValueError("refinement.image.min_effective_dpi must be positive")
        if int(self.table.get("long_row_character_threshold", 0)) <= 0:
            raise ValueError("refinement.table.long_row_character_threshold must be positive")
        if self.table.get("wide_table_policy", "preserve") not in {"preserve", "landscape_section", "review"}:
            raise ValueError("refinement.table.wide_table_policy must be preserve|landscape_section|review")
        for key in ("scan_headers_footers", "scan_footnotes_endnotes", "reject_broken_nested_fields"):
            if not isinstance(self.native_inventory.get(key), bool):
                raise ValueError(f"refinement.native_inventory.{key} must be boolean")
        for key in ("upgrade_manual", "rewrite_label"):
            if not isinstance(self.caption.get(key), bool):
                raise ValueError(f"refinement.caption.{key} must be boolean")
        for key in ("replace_manual_number", "hyperlink", "enable_pageref"):
            if not isinstance(self.cross_reference.get(key), bool):
                raise ValueError(f"refinement.cross_reference.{key} must be boolean")
        for key in ("insert_if_missing", "hyperlinks", "show_page_numbers", "page_break_before"):
            if not isinstance(self.toc.get(key), bool):
                raise ValueError(f"refinement.toc.{key} must be boolean")
        for key in ("wide_table_landscape", "front_matter_roman_pages"):
            if not isinstance(self.section.get(key), bool):
                raise ValueError(f"refinement.section.{key} must be boolean")
        if int(self.section.get("body_page_start", 0)) <= 0:
            raise ValueError("refinement.section.body_page_start must be positive")
        if not isinstance(self.table.get("repeat_header"), bool):
            raise ValueError("refinement.table.repeat_header must be boolean")
        if not isinstance(self.image.get("preserve_aspect_ratio"), bool):
            raise ValueError("refinement.image.preserve_aspect_ratio must be boolean")
        for name, value in (("table", self.table), ("image", self.image)):
            presets = value.get("presets")
            if not isinstance(presets, Mapping) or not all(isinstance(item, Mapping) for item in presets.values()):
                raise ValueError(f"refinement.{name}.presets must be an object of profile objects")
        self.table = merge_named_preset(
            self.table, self.table.get("presets", default_table_presets()), default_name="company",
        )
        self.image = merge_named_preset(
            self.image, self.image.get("presets", default_image_presets()), default_name="document",
        )
        if self.image.get("alignment", "preserve") not in {"preserve", "left", "center", "right"}:
            raise ValueError("refinement.image.alignment must be preserve|left|center|right")
        if not isinstance(self.style_fallbacks, Mapping):
            raise ValueError("refinement.style_fallbacks must be an object")
        validate_style_fallbacks(self.style_fallbacks)
        if not isinstance(self.front_matter.get("components", []), list):
            raise ValueError("refinement.front_matter.components must be a list")
        component_ids: set[str] = set()
        for index, component in enumerate(self.front_matter.get("components", [])):
            if not isinstance(component, Mapping):
                raise ValueError(f"refinement.front_matter.components[{index}] must be an object")
            if component.get("position", "document_start") not in {"document_start", "before", "after"}:
                raise ValueError(f"refinement.front_matter.components[{index}].position must be document_start|before|after")
            if component.get("position", "document_start") != "document_start" and not str(component.get("anchor", "")):
                raise ValueError(f"refinement.front_matter.components[{index}].anchor is required")
            required_roles = component.get("required_style_roles", [])
            if not isinstance(required_roles, list) or not all(isinstance(item, str) and item for item in required_roles):
                raise ValueError(f"refinement.front_matter.components[{index}].required_style_roles must be a string list")
            if not isinstance(component.get("allow_sections", False), bool):
                raise ValueError(f"refinement.front_matter.components[{index}].allow_sections must be boolean")
            component_id = str(component.get("component_id", "")).strip()
            if not component_id:
                raise ValueError(f"refinement.front_matter.components[{index}].component_id is required")
            if component_id in component_ids:
                raise ValueError(f"refinement.front_matter.components[{index}].component_id must be unique")
            component_ids.add(component_id)
            if component.get("section_role", "front_matter") not in {"cover", "front_matter"}:
                raise ValueError(f"refinement.front_matter.components[{index}].section_role must be cover|front_matter")
        if not isinstance(self.section.get("breaks", []), list):
            raise ValueError("refinement.section.breaks must be a list")
        break_types = {"next_page", "continuous", "odd_page", "even_page", "nextPage", "oddPage", "evenPage"}
        if self.section.get("body_section_break", "next_page") not in break_types:
            raise ValueError("refinement.section.body_section_break is invalid")
        _validate_page_numbering(self.section.get("page_numbering", {}), component_ids)
        for index, request in enumerate(self.section.get("breaks", [])):
            if not isinstance(request, Mapping):
                raise ValueError(f"refinement.section.breaks[{index}] must be an object")
            if not str(request.get("anchor", "")):
                raise ValueError(f"refinement.section.breaks[{index}].anchor is required")
            if request.get("position", "before") not in {"before", "after"}:
                raise ValueError(f"refinement.section.breaks[{index}].position must be before|after")
            if request.get("type", "next_page") not in break_types:
                raise ValueError(f"refinement.section.breaks[{index}].type is invalid")
            page_number = request.get("page_number", {})
            if not isinstance(page_number, Mapping) or (page_number and int(page_number.get("start", 0)) <= 0):
                raise ValueError(f"refinement.section.breaks[{index}].page_number is invalid")
        page_setup = self.section.get("page_setup", {})
        if not isinstance(page_setup, Mapping) or not isinstance(page_setup.get("enabled"), bool):
            raise ValueError("refinement.section.page_setup must be an object with enabled")
        if page_setup.get("apply_to", "all") not in {"all", "final"}:
            raise ValueError("refinement.section.page_setup.apply_to must be all|final")
        if page_setup.get("paper", "A4") not in _PAPER_SIZES_TWIPS:
            raise ValueError(f"refinement.section.page_setup.paper must be one of {sorted(_PAPER_SIZES_TWIPS)}")
        if page_setup.get("orientation", "portrait") not in {"portrait", "landscape"}:
            raise ValueError("refinement.section.page_setup.orientation must be portrait|landscape")
        if int(page_setup.get("columns", 0)) <= 0:
            raise ValueError("refinement.section.page_setup.columns must be positive")
        for key in (
            "width_twips", "height_twips", "margin_top_twips", "margin_bottom_twips",
            "margin_left_twips", "margin_right_twips", "header_distance_twips",
            "footer_distance_twips", "gutter_twips",
        ):
            if int(page_setup.get(key, -1)) < 0 or (key in {"width_twips", "height_twips"} and int(page_setup.get(key, 0)) <= 0):
                raise ValueError(f"refinement.section.page_setup.{key} is invalid")
        _validate_numbering_fallback(self.heading_numbering.get("fallback", {}), "heading_numbering.fallback")
        _validate_caption_profiles(self.caption.get("profiles", {}))
        toc_roles = self.toc.get("level_style_roles", {})
        if (
            not isinstance(toc_roles, Mapping)
            or any(str(level) not in toc_roles or not str(toc_roles[str(level)]) for level in range(1, 10))
        ):
            raise ValueError("refinement.toc.level_style_roles must bind levels 1..9")
        _validate_header_footer(self.header_footer)
        if self.formula.get("alignment", "center") not in {"left", "center", "right"}:
            raise ValueError("refinement.formula.alignment must be left|center|right")
        if self.formula.get("numbering", "chapter") not in {"preserve", "simple", "chapter"}:
            raise ValueError("refinement.formula.numbering must be preserve|simple|chapter")
        if not isinstance(self.formula.get("hide_legacy_mathtype_control_fields", True), bool):
            raise ValueError("refinement.formula.hide_legacy_mathtype_control_fields must be boolean")
        if self.bibliography.get("style", "preserve") != "preserve":
            raise ValueError("refinement.bibliography.style currently supports only preserve")
        _validate_numbering_level(self.list_formatting.get("fallback", {}), "list_formatting.fallback")
        _validate_numbering_level(self.appendix.get("fallback_numbering", {}), "appendix.fallback_numbering", require_start=False)
        for name, payload in (("list_formatting", self.list_formatting), ("appendix", self.appendix)):
            if payload.get("template_first", True) is not True:
                raise ValueError(f"refinement.{name}.template_first must remain true")
        if not isinstance(self.typography.get("auto_fix", True), bool):
            raise ValueError("refinement.typography.auto_fix must be boolean")
        for key in ("require_fresh_results", "export_pdf"):
            if not isinstance(self.field_update.get(key), bool):
                raise ValueError(f"refinement.field_update.{key} must be boolean")
        for key in (
            "fail_on_broken_reference", "fail_on_duplicate_bookmark",
            "fail_on_field_error_text", "fail_on_package_damage", "render_pdf", "visual_regression",
        ):
            if not isinstance(self.quality.get(key), bool):
                raise ValueError(f"refinement.quality.{key} must be boolean")
        if self.plugin_enabled("technical_content"):
            technical = self.technical_content
            if not all(isinstance(technical.get(key), Mapping) for key in ("code", "units", "symbols", "formula")):
                raise ValueError("refinement.technical_content sections must be objects")
            profiles = dict(self.micro_typography.get("language_profiles", {}))
            protected_types = list(self.micro_typography.get("format_protected_token_types", []))
            if technical.get("code", {}).get("preserve_whitespace", True) is not True:
                raise ValueError("refinement.technical_content.code.preserve_whitespace must remain true")
            if technical.get("formula", {}).get("preserve_omml", True) is not True:
                raise ValueError("refinement.technical_content.formula.preserve_omml must remain true")
            units = dict(technical.get("units", {}))
            if units.get("normalize_text", False):
                raise ValueError("refinement.technical_content.units.normalize_text is not supported; formatting is span-only")
            if units.get("enabled", True) and units.get("font"):
                profiles["technical_units"] = {
                    "token_types": ["number_unit"], "fonts": dict(units.get("font", {})),
                    "allow_text_normalization": bool(units.get("normalize_text", False)),
                }
                protected_types.append("number_unit")
            symbols = dict(technical.get("symbols", {}))
            if symbols.get("normalize_text", False):
                raise ValueError("refinement.technical_content.symbols.normalize_text is not supported; formatting is span-only")
            if symbols.get("enabled", True) and symbols.get("fonts"):
                profiles["technical_symbols"] = {
                    "token_types": ["technical_symbol"], "fonts": dict(symbols.get("fonts", {})),
                    "allow_text_normalization": bool(symbols.get("normalize_text", False)),
                }
                protected_types.append("technical_symbol")
            self.micro_typography["language_profiles"] = profiles
            self.micro_typography["format_protected_token_types"] = sorted(set(protected_types))
        # The outer workflow mode is authoritative. A nested profile cannot
        # accidentally apply micro changes during an audit-only run.
        self.micro_typography["mode"] = self.mode
        self.micro_typography = resolve_micro_typography_config(self.micro_typography, strict=self.strict)

    @staticmethod
    def plugin_sections() -> tuple[str, ...]:
        return (
            "heading_numbering", "caption", "cross_reference", "toc", "section", "table", "image",
            "formula", "typography", "front_matter", "header_footer", "list_formatting", "paragraph_types",
            "footnote_endnote", "appendix", "bibliography", "technical_content", "micro_typography",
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
        payload = _normalize_legacy_config(payload)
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


def _validate_numbering_fallback(value: Any, path: str) -> None:
    if not isinstance(value, Mapping):
        raise ValueError(f"refinement.{path} must be an object")
    if not isinstance(value.get("enabled", True), bool) or not isinstance(value.get("template_first", True), bool):
        raise ValueError(f"refinement.{path} enabled/template_first must be boolean")
    if not value.get("template_first", True):
        raise ValueError(f"refinement.{path}.template_first must remain true")
    levels = value.get("levels")
    if not isinstance(levels, Mapping):
        raise ValueError(f"refinement.{path}.levels must be an object")
    for level in range(1, 10):
        item = levels.get(str(level))
        if not isinstance(item, Mapping):
            raise ValueError(f"refinement.{path}.levels.{level} is required")
        _validate_numbering_level(item, f"{path}.levels.{level}")


def _validate_feature_keys(config: RefinementConfig) -> None:
    defaults = RefinementConfig().to_dict()
    extras = {
        "table": _TABLE_PROFILE_KEYS,
        "image": _IMAGE_PROFILE_KEYS,
    }
    for name in config.plugin_sections():
        if name == "micro_typography":
            continue  # resolved by its dedicated strict schema
        payload = getattr(config, name)
        allowed = set(defaults[name]) | set(extras.get(name, set()))
        unknown = sorted(set(payload) - allowed)
        if unknown:
            raise ValueError(f"Unknown refinement.{name} configuration keys: {unknown}")


def _validate_numbering_level(value: Any, path: str, *, require_start: bool = True) -> None:
    if not isinstance(value, Mapping):
        raise ValueError(f"refinement.{path} must be an object")
    if require_start and int(value.get("start", 0)) <= 0:
        raise ValueError(f"refinement.{path}.start must be positive")
    if not str(value.get("number_format", "")) or not str(value.get("level_text", "")):
        raise ValueError(f"refinement.{path} requires number_format and level_text")
    if value.get("suffix", "tab") not in {"tab", "space", "nothing"}:
        raise ValueError(f"refinement.{path}.suffix must be tab|space|nothing")
    if value.get("alignment", "left") not in {"left", "center", "right"}:
        raise ValueError(f"refinement.{path}.alignment must be left|center|right")
    for key in ("left_twips", "hanging_twips", "tab_twips"):
        if key in value and int(value[key]) < 0:
            raise ValueError(f"refinement.{path}.{key} must be non-negative")


def _validate_caption_profiles(value: Any) -> None:
    if not isinstance(value, Mapping):
        raise ValueError("refinement.caption.profiles must be an object")
    for kind in ("figure", "table", "formula"):
        profile = value.get(kind)
        if not isinstance(profile, Mapping):
            raise ValueError(f"refinement.caption.profiles.{kind} is required")
        for key in ("label", "sequence", "style_role"):
            if not str(profile.get(key, "")):
                raise ValueError(f"refinement.caption.profiles.{kind}.{key} is required")
        if profile.get("mode", "chapter") not in {"simple", "chapter"}:
            raise ValueError(f"refinement.caption.profiles.{kind}.mode must be simple|chapter")
        if profile.get("separator", "-") not in {"-", ".", "．"}:
            raise ValueError(f"refinement.caption.profiles.{kind}.separator must be - or .")
        if not str(profile.get("number_format", "")):
            raise ValueError(f"refinement.caption.profiles.{kind}.number_format is required")
        sequence = str(profile.get("sequence", ""))
        if not sequence or not sequence[0].isalpha() or not sequence.isascii() or not sequence.replace("_", "").isalnum():
            raise ValueError(f"refinement.caption.profiles.{kind}.sequence is invalid")
        if not 1 <= int(profile.get("chapter_level", 1)) <= 9:
            raise ValueError(f"refinement.caption.profiles.{kind}.chapter_level must be 1..9")
        if profile.get("position") not in {"above", "below", "right"}:
            raise ValueError(f"refinement.caption.profiles.{kind}.position is invalid")


def _validate_header_footer(value: Any) -> None:
    if not isinstance(value, Mapping):
        raise ValueError("refinement.header_footer must be an object")
    for key in ("different_first_page", "different_odd_even"):
        if value.get(key) is not None and not isinstance(value.get(key), bool):
            raise ValueError(f"refinement.header_footer.{key} must be boolean or null")
    if not isinstance(value.get("replace_content", False), bool):
        raise ValueError("refinement.header_footer.replace_content must be boolean")
    if value.get("page_number_pattern") is not None and not isinstance(value.get("page_number_pattern"), str):
        raise ValueError("refinement.header_footer.page_number_pattern must be a string or null")
    if value.get("link_to_previous", "preserve") not in {"preserve", "link", "unlink"}:
        raise ValueError("refinement.header_footer.link_to_previous must be preserve|link|unlink")
    if value.get("alignment", "preserve") not in {"preserve", "left", "center", "right"}:
        raise ValueError("refinement.header_footer.alignment must be preserve|left|center|right")
    patterns = value.get("patterns", {})
    if not isinstance(patterns, Mapping):
        raise ValueError("refinement.header_footer.patterns must be an object")
    for story, variants in patterns.items():
        if story not in {"header", "footer"} or not isinstance(variants, Mapping):
            raise ValueError("refinement.header_footer.patterns supports header/footer objects")
        for variant, pattern in variants.items():
            if variant not in {"default", "even", "first"} or not isinstance(pattern, str):
                raise ValueError("refinement.header_footer pattern variants must be default|even|first strings")
    overrides = value.get("section_overrides", [])
    if not isinstance(overrides, list) or not all(isinstance(item, Mapping) for item in overrides):
        raise ValueError("refinement.header_footer.section_overrides must be an object list")
    for index, override in enumerate(overrides):
        has_index = "index" in override
        has_role = "role" in override
        if not has_index and not has_role:
            raise ValueError(f"refinement.header_footer.section_overrides[{index}] requires index or role")
        if has_index and int(override.get("index", -1)) < 0:
            raise ValueError(f"refinement.header_footer.section_overrides[{index}].index must be non-negative")
        role = str(override.get("role", ""))
        if has_role and role not in {"cover", "front_matter", "body"}:
            raise ValueError(f"refinement.header_footer.section_overrides[{index}].role is invalid")
        expected_index = {"cover": 0, "front_matter": 1, "body": 2}.get(role)
        if has_index and has_role and int(override["index"]) != expected_index:
            raise ValueError(f"refinement.header_footer.section_overrides[{index}] has conflicting index/role")
        for key in ("suppress_page_fields",):
            if key in override and not isinstance(override[key], bool):
                raise ValueError(f"refinement.header_footer.section_overrides[{index}].{key} must be boolean")
        if "link_to_previous" in override and override["link_to_previous"] not in {True, False, "preserve", "link", "unlink"}:
            raise ValueError(f"refinement.header_footer.section_overrides[{index}].link_to_previous is invalid")


def _validate_page_numbering(value: Any, component_ids: set[str]) -> None:
    if not isinstance(value, Mapping) or not isinstance(value.get("enabled"), bool):
        raise ValueError("refinement.section.page_numbering must be an object with enabled")
    for role in ("cover", "front_matter", "body"):
        item = value.get(role)
        if not isinstance(item, Mapping):
            raise ValueError(f"refinement.section.page_numbering.{role} must be an object")
        if not isinstance(item.get("visible", role != "cover"), bool):
            raise ValueError(f"refinement.section.page_numbering.{role}.visible must be boolean")
    cover_id = str(value.get("cover", {}).get("component_id", ""))
    if value.get("enabled") and cover_id and component_ids and cover_id not in component_ids:
        raise ValueError("refinement.section.page_numbering.cover.component_id is not a configured component")
    for role in ("front_matter", "body"):
        item = value[role]
        if str(item.get("format", "")) not in {"lowerRoman", "upperRoman", "decimal"}:
            raise ValueError(f"refinement.section.page_numbering.{role}.format is invalid")
        if int(item.get("start", 0)) <= 0:
            raise ValueError(f"refinement.section.page_numbering.{role}.start must be positive")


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


def _normalize_legacy_config(payload: Mapping[str, Any]) -> Dict[str, Any]:
    """Translate supported legacy aliases before merging with engine defaults."""

    result = deepcopy(dict(payload))
    section = result.get("section")
    if isinstance(section, Mapping):
        normalized_section = dict(section)
        result["section"] = normalized_section
        section = normalized_section
    if isinstance(section, Mapping) and isinstance(section.get("page_setup"), Mapping):
        normalized_section = dict(section)
        page_setup = dict(section["page_setup"])
        paper = str(page_setup.get("paper", "A4"))
        if paper in _PAPER_SIZES_TWIPS:
            width, height = _PAPER_SIZES_TWIPS[paper]
            page_setup.setdefault("width_twips", width)
            page_setup.setdefault("height_twips", height)
        normalized_section["page_setup"] = page_setup
        result["section"] = normalized_section
    front_matter = result.get("front_matter")
    if isinstance(front_matter, Mapping) and isinstance(front_matter.get("components"), list):
        normalized_front = dict(front_matter)
        normalized_components = []
        for index, component in enumerate(front_matter.get("components", [])):
            if not isinstance(component, Mapping):
                normalized_components.append(component)
                continue
            item = dict(component)
            item.setdefault("component_id", f"component_{index + 1}")
            item.setdefault("section_role", "cover" if index == 0 and item.get("position", "document_start") == "document_start" else "front_matter")
            normalized_components.append(item)
        normalized_front["components"] = normalized_components
        result["front_matter"] = normalized_front
    caption = result.get("caption")
    if isinstance(caption, Mapping):
        normalized_caption = dict(caption)
        profiles = deepcopy(dict(normalized_caption.get("profiles") or {}))
        for kind in ("figure", "table", "formula"):
            profile = dict(profiles.get(kind) or {})
            if "separator" in normalized_caption:
                profile.setdefault("separator", normalized_caption["separator"])
            if "numbering" in normalized_caption:
                numbering_mode = str(normalized_caption["numbering"])
                profile.setdefault("mode", "simple" if numbering_mode == "sequence" else numbering_mode)
            position_key = f"{kind}_position"
            if position_key in normalized_caption:
                profile.setdefault("position", normalized_caption[position_key])
            if profile:
                profiles[kind] = profile
        if profiles:
            normalized_caption["profiles"] = profiles
        result["caption"] = normalized_caption
    formula = result.get("formula")
    if isinstance(formula, Mapping) and formula.get("numbering") in {"simple", "chapter"}:
        normalized_caption = dict(result.get("caption") or {})
        profiles = deepcopy(dict(normalized_caption.get("profiles") or {}))
        formula_profile = dict(profiles.get("formula") or {})
        formula_profile.setdefault("mode", str(formula["numbering"]))
        profiles["formula"] = formula_profile
        normalized_caption["profiles"] = profiles
        result["caption"] = normalized_caption
    table = result.get("table")
    if isinstance(table, Mapping) and "allow_row_break" in table:
        normalized = dict(table)
        legacy_value = normalized.pop("allow_row_break")
        if not isinstance(legacy_value, bool):
            raise ValueError("refinement.table.allow_row_break must be boolean")
        normalized.setdefault("row_break_policy", "allow" if legacy_value else "avoid")
        result["table"] = normalized
        table = normalized
    if isinstance(table, Mapping):
        configured_presets = table.get("presets", {})
        if configured_presets is not None and not isinstance(configured_presets, Mapping):
            raise ValueError("refinement.table.presets must be an object")
        presets = _deep_merge(default_table_presets(), dict(configured_presets or {}))
        preset_name = str(table.get("preset", "company"))
        if preset_name not in presets or not isinstance(presets[preset_name], Mapping):
            raise ValueError(f"Unknown refinement.table preset: {preset_name}")
        selected_profile = _deep_merge(
            dict(presets[preset_name]),
            {key: deepcopy(value) for key, value in table.items() if key in _TABLE_PROFILE_KEYS},
        )
        micro = dict(result.get("micro_typography") or {})
        explicit_table_defaults = dict(micro.get("table_defaults") or {})
        resolved_micro_preset = preset_name if preset_name in default_table_presets() else "custom"
        explicit_preset = explicit_table_defaults.get("preset")
        if explicit_preset is not None and str(explicit_preset) != resolved_micro_preset:
            table_defaults = explicit_table_defaults
        else:
            table_defaults = _deep_merge(selected_profile, explicit_table_defaults)
        table_defaults["preset"] = str(explicit_preset or resolved_micro_preset)
        micro["table_defaults"] = table_defaults
        result["micro_typography"] = micro
    return result
