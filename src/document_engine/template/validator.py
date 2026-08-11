from __future__ import annotations

from typing import Any, Dict, Iterable, List

from document_engine.refinement.config import RefinementConfig
from document_engine.template.style_binding_resolver import PARAGRAPH_ROLES, TABLE_ROLES, StyleBindingResolver
from document_engine.template.style_catalog import StyleCatalog
from document_engine.template_style.anchor_mapping import StyleAnchorMapping
from document_engine.tree.schema import DocumentTree

from .profile import TemplateProfile


REQUIRED_TOP_LEVEL = ["name", "version", "styles", "numbering", "layout", "toc", "header_footer", "validation_rules"]
CORE_TEMPLATE_STYLES = [
    "document_title",
    "heading.level_1",
    "heading.level_2",
    "heading.level_3",
    "heading.level_4",
    "paragraph.normal",
    "caption.figure",
    "caption.table",
]
TOC_STYLE_ROLES = {"toc.heading", *{f"toc.level_{level}" for level in range(1, 10)}}
OPTIONAL_BASE_STYLE_ROLES = sorted(
    (PARAGRAPH_ROLES | TABLE_ROLES) - set(CORE_TEMPLATE_STYLES) - TOC_STYLE_ROLES
)
# Compatibility export for callers that treated REQUIRED_STYLES as the hard
# template contract. Optional roles are now verified against refinement.
REQUIRED_STYLES = CORE_TEMPLATE_STYLES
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
    for key in CORE_TEMPLATE_STYLES:
        if not profile.style_for(key):
            issues.append({"severity": "error", "code": "core_template_style_missing", "style_key": key})
    return issues


def validate_template_coverage(
    profile: TemplateProfile,
    catalog: StyleCatalog,
    *,
    anchor_mapping: StyleAnchorMapping | None = None,
    refinement: RefinementConfig | None = None,
) -> Dict[str, Any]:
    """Validate hard template roles and refinement-backed optional roles."""

    resolver = StyleBindingResolver()
    empty_tree = DocumentTree()
    core_result = resolver.resolve(
        empty_tree,
        profile,
        catalog,
        anchor_mapping=anchor_mapping,
        strict=False,
        required_roles=CORE_TEMPLATE_STYLES,
        fallback_styles={},
        allow_semantic_role_fallback=False,
    )
    core_issues = [
        _classified_issue(issue, requirement="core", severity="error", code="core_template_style_missing")
        for issue in core_result.get("issues", [])
    ]
    core_coverage = _coverage_rows(CORE_TEMPLATE_STYLES, core_result, requirement="core")

    optional_roles = set(OPTIONAL_BASE_STYLE_ROLES)
    if refinement is not None:
        optional_roles.update(_configured_style_roles(refinement))
    optional_roles.difference_update(CORE_TEMPLATE_STYLES)
    fallback_enabled = bool(
        refinement is not None
        and refinement.enabled
        and refinement.style_fallbacks.get("enabled", True)
    )
    fallback_styles = (
        dict(refinement.style_fallbacks.get("styles", {}))
        if fallback_enabled and refinement is not None
        else {}
    )
    optional_result = resolver.resolve(
        empty_tree,
        profile,
        catalog,
        anchor_mapping=anchor_mapping,
        strict=False,
        required_roles=sorted(optional_roles),
        fallback_styles=fallback_styles,
        allow_semantic_role_fallback=False,
    )
    optional_issues = [
        _optional_issue(issue, refinement=refinement, fallback_enabled=fallback_enabled)
        for issue in optional_result.get("issues", [])
    ]
    optional_coverage = _coverage_rows(optional_roles, optional_result, requirement="optional")

    issues = [*core_issues, *optional_issues]
    if any(issue["severity"] == "error" for issue in issues):
        status = "blocked"
    elif any(issue["severity"] == "warning" for issue in issues):
        status = "review_required"
    else:
        status = "passed"
    covered_optional = sorted(
        row["semantic_role"]
        for row in optional_coverage
        if row["coverage_source"] != "uncovered"
    )
    uncovered_optional = sorted(set(optional_roles) - set(covered_optional))
    return {
        "schema_version": "template-validation-result-v2",
        "status": status,
        "valid": status == "passed",
        "template_core_valid": not core_issues,
        "core_issues": core_issues,
        "optional_issues": optional_issues,
        # Compatibility fields retained for existing JSON consumers.
        "profile_issues": issues,
        "binding_issues": [
            *[dict(issue) for issue in core_result.get("issues", [])],
            *[dict(issue) for issue in optional_result.get("issues", [])],
        ],
        "core_coverage": core_coverage,
        "refinement_coverage": {
            "provided": refinement is not None,
            "enabled": bool(refinement.enabled) if refinement is not None else False,
            "style_fallbacks_enabled": fallback_enabled,
            "required_roles": sorted(optional_roles),
            "covered_roles": covered_optional,
            "uncovered_roles": uncovered_optional,
            "roles": optional_coverage,
        },
        "style_catalog": catalog.to_dict(),
    }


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

    for key in CORE_TEMPLATE_STYLES:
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


def _configured_style_roles(config: RefinementConfig) -> set[str]:
    roles: set[str] = set()
    if config.plugin_enabled("toc"):
        start, end = [int(value) for value in config.toc.get("levels", [1, 3])]
        roles.add(str(config.toc.get("heading_style_role", "toc.heading")))
        level_roles = dict(config.toc.get("level_style_roles", {}))
        roles.update(str(level_roles.get(str(level), f"toc.level_{level}")) for level in range(start, end + 1))
    if config.plugin_enabled("formula"):
        roles.add(str(config.formula.get("style_role", "formula.normal")))
    if config.plugin_enabled("appendix"):
        roles.add(str(config.appendix.get("style_role", "appendix.heading")))
    if config.plugin_enabled("bibliography"):
        roles.add(str(config.bibliography.get("style_role", "bibliography.entry")))
    if config.plugin_enabled("technical_content") and config.technical_content.get("code", {}).get("enabled", True):
        roles.add(str(config.technical_content.get("code", {}).get("style_role", "paragraph.code")))
    if config.plugin_enabled("front_matter"):
        for component in config.front_matter.get("components", []):
            roles.update(str(role) for role in component.get("required_style_roles", []))
    return {role for role in roles if role}


def _classified_issue(
    issue: Dict[str, Any],
    *,
    requirement: str,
    severity: str,
    code: str,
) -> Dict[str, Any]:
    result = dict(issue)
    result["source_code"] = str(issue.get("code", ""))
    result["code"] = code
    result["severity"] = severity
    result["requirement"] = requirement
    return result


def _optional_issue(
    issue: Dict[str, Any],
    *,
    refinement: RefinementConfig | None,
    fallback_enabled: bool,
) -> Dict[str, Any]:
    explicit_mapping = bool(issue.get("candidate")) or bool(issue.get("mapping_source"))
    unsafe_binding = issue.get("code") != "TEMPLATE_STYLE_MISSING" or explicit_mapping
    if unsafe_binding:
        return _classified_issue(
            issue,
            requirement="optional",
            severity="error",
            code="optional_template_binding_invalid",
        )
    if refinement is None:
        return _classified_issue(
            issue,
            requirement="optional",
            severity="warning",
            code="refinement_coverage_unverified",
        )
    if not fallback_enabled:
        return _classified_issue(
            issue,
            requirement="optional",
            severity="error",
            code="refinement_fallback_disabled",
        )
    return _classified_issue(
        issue,
        requirement="optional",
        severity="error",
        code="refinement_style_uncovered",
    )


def _coverage_rows(
    roles: Iterable[str],
    result: Dict[str, Any],
    *,
    requirement: str,
) -> list[Dict[str, Any]]:
    bindings = {item["semantic_role"]: item for item in result.get("bindings", [])}
    rows = []
    for role in sorted(set(roles)):
        binding = bindings.get(role)
        if binding is None:
            rows.append(
                {
                    "semantic_role": role,
                    "requirement": requirement,
                    "coverage_source": "uncovered",
                }
            )
            continue
        binding_source = str(binding.get("binding_source", ""))
        rows.append(
            {
                "semantic_role": role,
                "requirement": requirement,
                "coverage_source": _coverage_source(binding_source),
                "binding_source": binding_source,
                "style_id": binding.get("style_id"),
                "style_name": binding.get("style_name"),
            }
        )
    return rows


def _coverage_source(binding_source: str) -> str:
    if binding_source == "configured_fallback":
        return "refinement_fallback"
    if binding_source == "template_catalog_fallback":
        return "template_catalog"
    if binding_source in {"explicit_profile_fallback", "legacy_profile_alias", "semantic_role_fallback"}:
        return "template_profile"
    return "template_anchor"
