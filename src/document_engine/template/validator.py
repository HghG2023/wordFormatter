from __future__ import annotations

from typing import Any, Dict, List

from .profile import TemplateProfile


REQUIRED_TOP_LEVEL = ["name", "version", "styles", "numbering", "layout", "toc", "header_footer", "validation_rules"]
REQUIRED_STYLES = [
    "document_title",
    "heading.level_1",
    "heading.level_2",
    "heading.level_3",
    "heading.level_4",
    "heading.level_5",
    "heading.level_6",
    "paragraph.normal",
    "figure.container",
    "caption.figure",
    "caption.table",
    "caption.formula",
    "table.normal",
    "reference.normal",
    "appendix.normal",
]
REQUIRED_NUMBERING = ["heading_formats", "asset_formats", "reset_assets_by_chapter"]
REQUIRED_LAYOUT = [
    "page_break_before_heading_1",
    "keep_heading_with_next",
    "keep_caption_with_asset",
    "fit_images_to_page_width",
    "max_image_width_inches",
    "repeat_table_header",
    "insert_toc",
]
REQUIRED_TOC = ["enabled", "levels"]
REQUIRED_HEADER_FOOTER = ["enabled", "source"]
REQUIRED_VALIDATION = ["require_toc", "require_header_footer", "fail_on_missing_style"]


def validate_template_profile(profile: TemplateProfile) -> List[Dict[str, str]]:
    issues: List[Dict[str, str]] = []
    for key in REQUIRED_STYLES:
        if not profile.style_for(key):
            issues.append({"severity": "warning", "code": "template_style_missing", "style_key": key})
    return issues


def validate_json_profile_data(data: Dict[str, Any]) -> List[Dict[str, str]]:
    issues: List[Dict[str, str]] = []
    for key in REQUIRED_TOP_LEVEL:
        if key not in data:
            issues.append(_missing(key))
    if issues:
        return issues

    _require_object(data, "styles", issues)
    _require_object(data, "numbering", issues)
    _require_object(data, "layout", issues)
    _require_object(data, "toc", issues)
    _require_object(data, "header_footer", issues)
    _require_object(data, "validation_rules", issues)

    for key in REQUIRED_STYLES:
        if not data.get("styles", {}).get(key):
            issues.append(_missing(f"styles.{key}"))
    for key in REQUIRED_NUMBERING:
        if key not in data.get("numbering", {}):
            issues.append(_missing(f"numbering.{key}"))
    for key in REQUIRED_LAYOUT:
        if key not in data.get("layout", {}):
            issues.append(_missing(f"layout.{key}"))
    for key in REQUIRED_TOC:
        if key not in data.get("toc", {}):
            issues.append(_missing(f"toc.{key}"))
    for key in REQUIRED_HEADER_FOOTER:
        if key not in data.get("header_footer", {}):
            issues.append(_missing(f"header_footer.{key}"))
    source = data.get("header_footer", {}).get("source")
    if source is not None and source not in {"template_docx", "json", "none"}:
        issues.append({"severity": "error", "code": "invalid_value", "path": "header_footer.source", "message": "Expected template_docx, json, or none."})
    for key in REQUIRED_VALIDATION:
        if key not in data.get("validation_rules", {}):
            issues.append(_missing(f"validation_rules.{key}"))
    return issues


def _require_object(data: Dict[str, Any], key: str, issues: List[Dict[str, str]]) -> None:
    if key in data and not isinstance(data[key], dict):
        issues.append({"severity": "error", "code": "invalid_type", "path": key, "message": "Expected object."})


def _missing(path: str) -> Dict[str, str]:
    return {"severity": "error", "code": "missing_field", "path": path, "message": "Required field is missing."}
