from __future__ import annotations

from typing import Any, Mapping

from .profiles import default_micro_typography_config, merge_profiles
from document_engine.refinement.detail_profiles import default_table_presets


_TOP_LEVEL = set(default_micro_typography_config())
_SAFETY_LEVELS = {"conservative", "standard", "strict"}
_MODES = {"apply", "dry_run", "audit_only", "dry-run", "audit-only"}


def resolve_micro_typography_config(value: Mapping[str, Any] | None, *, strict: bool = True) -> dict[str, Any]:
    payload = dict(value or {})
    unknown = sorted(set(payload) - _TOP_LEVEL)
    if unknown and strict:
        raise ValueError(f"Unknown micro_typography configuration keys: {unknown}")
    defaults = default_micro_typography_config()
    selected = {key: item for key, item in payload.items() if key in _TOP_LEVEL}
    result = merge_profiles(defaults, selected)
    table_overlay = selected.get("table_defaults", {})
    if not isinstance(table_overlay, Mapping):
        raise ValueError("micro_typography.table_defaults must be an object")
    preset_name = str(table_overlay.get("preset", defaults["table_defaults"].get("preset", "company")))
    presets = default_table_presets()
    if preset_name not in presets and preset_name != "custom":
        raise ValueError(f"Unknown micro_typography.table_defaults preset: {preset_name}")
    preset_profile = presets.get(preset_name, {})
    result["table_defaults"] = merge_profiles(defaults["table_defaults"], preset_profile, table_overlay)
    result["table_defaults"]["preset"] = preset_name
    result["mode"] = str(result.get("mode", "apply")).replace("-", "_")
    if result["mode"] not in {item.replace("-", "_") for item in _MODES}:
        raise ValueError(f"Unsupported micro_typography.mode: {result['mode']}")
    if result.get("safety_level") not in _SAFETY_LEVELS:
        raise ValueError(f"Unsupported micro_typography.safety_level: {result.get('safety_level')}")
    if int(result.get("max_layout_iterations", 0)) not in {1, 2, 3}:
        raise ValueError("micro_typography.max_layout_iterations must be 1..3")
    if result.get("render_validation") not in {"auto", "word", "libreoffice", "none"}:
        raise ValueError("micro_typography.render_validation must be auto|word|libreoffice|none")
    if not isinstance(result.get("language_profiles"), Mapping) or not isinstance(result.get("location_profiles"), Mapping):
        raise ValueError("micro_typography language/location profiles must be objects")
    if not isinstance(result.get("rules"), list) or not isinstance(result.get("overrides"), list):
        raise ValueError("micro_typography rules/overrides must be lists")
    protected_types = result.get("format_protected_token_types", [])
    if not isinstance(protected_types, list) or not all(isinstance(item, str) for item in protected_types):
        raise ValueError("micro_typography.format_protected_token_types must be a string list")
    _validate_table_defaults(result.get("table_defaults"))
    return result


def _validate_table_defaults(value: Any) -> None:
    if not isinstance(value, Mapping):
        raise ValueError("micro_typography.table_defaults must be an object")
    if value.get("apply_to") != "all":
        raise ValueError("micro_typography.table_defaults.apply_to currently supports only 'all'")
    header_rows = value.get("header_rows", "auto")
    if header_rows != "auto" and (not isinstance(header_rows, int) or isinstance(header_rows, bool) or header_rows < 1):
        raise ValueError("micro_typography.table_defaults.header_rows must be 'auto' or a positive integer")
    if value.get("header_position", "top") != "top":
        raise ValueError("micro_typography.table_defaults.header_position currently supports only 'top'")
    max_header_rows = value.get("max_header_rows", 2)
    if not isinstance(max_header_rows, int) or isinstance(max_header_rows, bool) or not 1 <= max_header_rows <= 3:
        raise ValueError("micro_typography.table_defaults.max_header_rows must be 1..3")
    if value.get("horizontal_alignment") not in {"auto", "preserve", "left", "center", "right", "justify", "distribute"}:
        raise ValueError("Unsupported table_defaults.horizontal_alignment")
    if value.get("vertical_alignment") not in {"preserve", "top", "center", "bottom"}:
        raise ValueError("Unsupported table_defaults.vertical_alignment")
    if value.get("row_break_policy") not in {"allow", "avoid", "auto", "preserve"}:
        raise ValueError("Unsupported table_defaults.row_break_policy")
    if value.get("border_preset", "preserve") not in {"preserve", "company", "academic", "three_line", "grid", "none"}:
        raise ValueError("Unsupported table_defaults.border_preset")
    font_size = value.get("font_size_pt")
    if font_size is not None and float(font_size) <= 0:
        raise ValueError("table_defaults.font_size_pt must be positive")
    line_spacing = value.get("line_spacing")
    if line_spacing is not None and float(line_spacing) <= 0:
        raise ValueError("table_defaults.line_spacing must be positive")
    for section in ("fonts", "languages", "indentation_pt", "paragraph_spacing_pt", "cell_margins_twips", "header", "body", "cleanup"):
        if not isinstance(value.get(section), Mapping):
            raise ValueError(f"table_defaults.{section} must be an object")
    header = value.get("header", {})
    if not isinstance(header.get("bold_once", True), bool):
        raise ValueError("table_defaults.header.bold_once must be boolean")
    if int(header.get("max_cell_characters", 48)) < 1:
        raise ValueError("table_defaults.header.max_cell_characters must be positive")
