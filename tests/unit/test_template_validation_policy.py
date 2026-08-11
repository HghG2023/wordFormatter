from __future__ import annotations

import json
from pathlib import Path

from document_engine.cli.main import main as cli_main
from document_engine.refinement.config import RefinementConfig
from document_engine.template.loader import _fill_profile_defaults
from document_engine.template.profile import TemplateProfile
from document_engine.template.style_catalog import StyleCatalog, StyleCatalogEntry
from document_engine.template.validator import CORE_TEMPLATE_STYLES, validate_template_coverage


ROOT = Path(__file__).resolve().parents[2]


def _profile(*, omit: set[str] | None = None, extra: dict[str, str] | None = None) -> TemplateProfile:
    omitted = omit or set()
    styles = {role: _style_name(role) for role in CORE_TEMPLATE_STYLES if role not in omitted}
    styles.update(extra or {})
    return TemplateProfile(styles=styles)


def _catalog(*extra: StyleCatalogEntry) -> StyleCatalog:
    entries = [
        StyleCatalogEntry("Normal", "Normal", "paragraph"),
        StyleCatalogEntry("TableNormal", "Normal Table", "table"),
        *[
            StyleCatalogEntry(_style_name(role), _style_name(role), "paragraph")
            for role in CORE_TEMPLATE_STYLES
        ],
        *extra,
    ]
    return StyleCatalog("tpl", "sha256:template", "template.docx", entries)


def _style_name(role: str) -> str:
    return "Core" + role.replace(".", "_").title().replace("_", "")


def test_docx_bundle_default_profile_only_fills_core_styles() -> None:
    data: dict[str, object] = {}

    _fill_profile_defaults(data)

    assert set(data["styles"]) == set(CORE_TEMPLATE_STYLES)


def test_missing_optional_styles_without_refinement_requires_review() -> None:
    result = validate_template_coverage(_profile(), _catalog())

    assert result["status"] == "review_required"
    assert result["valid"] is False
    assert result["template_core_valid"] is True
    assert result["optional_issues"]
    assert {issue["severity"] for issue in result["optional_issues"]} == {"warning"}
    assert {issue["code"] for issue in result["optional_issues"]} == {"refinement_coverage_unverified"}


def test_default_refinement_covers_all_optional_base_styles() -> None:
    result = validate_template_coverage(_profile(), _catalog(), refinement=RefinementConfig())

    assert result["status"] == "passed"
    assert result["valid"] is True
    assert result["refinement_coverage"]["uncovered_roles"] == []
    assert "refinement_fallback" in {
        row["coverage_source"] for row in result["refinement_coverage"]["roles"]
    }


def test_core_caption_cannot_be_replaced_by_refinement_fallback() -> None:
    result = validate_template_coverage(
        _profile(omit={"caption.figure"}),
        _catalog(),
        refinement=RefinementConfig(),
    )

    assert result["status"] == "blocked"
    assert result["template_core_valid"] is False
    assert any(issue["semantic_role"] == "caption.figure" for issue in result["core_issues"])


def test_builtin_heading_five_and_six_are_template_catalog_coverage() -> None:
    catalog = _catalog(
        StyleCatalogEntry("Heading5", "Heading 5", "paragraph"),
        StyleCatalogEntry("Heading6", "Heading 6", "paragraph"),
    )

    result = validate_template_coverage(_profile(), catalog, refinement=RefinementConfig())
    rows = {row["semantic_role"]: row for row in result["refinement_coverage"]["roles"]}

    assert result["status"] == "passed"
    assert rows["heading.level_5"]["coverage_source"] == "template_catalog"
    assert rows["heading.level_6"]["coverage_source"] == "template_catalog"


def test_disabled_refinement_cannot_prove_optional_coverage() -> None:
    result = validate_template_coverage(
        _profile(),
        _catalog(),
        refinement=RefinementConfig.from_dict({"enabled": False}),
    )

    assert result["status"] == "blocked"
    assert {issue["code"] for issue in result["optional_issues"]} == {"refinement_fallback_disabled"}


def test_missing_or_invalid_configured_fallback_blocks() -> None:
    missing = RefinementConfig()
    missing.style_fallbacks["styles"].pop("heading.level_5")
    missing_result = validate_template_coverage(_profile(), _catalog(), refinement=missing)

    invalid_base = RefinementConfig()
    invalid_base.style_fallbacks["styles"]["heading.level_5"]["based_on"] = "MissingBase"
    invalid_result = validate_template_coverage(_profile(), _catalog(), refinement=invalid_base)

    assert missing_result["status"] == "blocked"
    assert any(issue["semantic_role"] == "heading.level_5" for issue in missing_result["optional_issues"])
    assert invalid_result["status"] == "blocked"
    assert any(issue["source_code"] == "fallback_based_on_unresolvable" for issue in invalid_result["optional_issues"])


def test_fallback_style_type_must_match_semantic_role() -> None:
    refinement = RefinementConfig()
    fallback = refinement.style_fallbacks["styles"]["heading.level_5"]
    fallback.update({
        "style_type": "table",
        "based_on": "Normal Table",
    })

    result = validate_template_coverage(_profile(), _catalog(), refinement=refinement)

    assert result["status"] == "blocked"
    issue = next(item for item in result["optional_issues"] if item["semantic_role"] == "heading.level_5")
    assert issue["source_code"] == "fallback_style_type_mismatch"


def test_explicit_invalid_optional_mapping_is_not_hidden_by_fallback() -> None:
    result = validate_template_coverage(
        _profile(extra={"heading.level_5": "MissingExplicitStyle"}),
        _catalog(),
        refinement=RefinementConfig(),
    )

    issue = next(item for item in result["optional_issues"] if item["semantic_role"] == "heading.level_5")
    assert result["status"] == "blocked"
    assert issue["code"] == "optional_template_binding_invalid"
    assert issue["candidate"] == "MissingExplicitStyle"


def test_legacy_appendix_alias_is_accepted_and_reference_normal_is_not_required() -> None:
    profile = _profile(extra={
        "appendix.normal": "LegacyAppendix",
        "reference.normal": "MissingLegacyReference",
    })
    catalog = _catalog(StyleCatalogEntry("LegacyAppendix", "LegacyAppendix", "paragraph"))

    result = validate_template_coverage(profile, catalog, refinement=RefinementConfig())
    rows = {row["semantic_role"]: row for row in result["refinement_coverage"]["roles"]}

    assert result["status"] == "passed"
    assert rows["appendix.heading"]["binding_source"] == "legacy_profile_alias"
    assert all(issue.get("semantic_role") != "reference.normal" for issue in result["profile_issues"])


def test_validate_template_cli_uses_three_state_exit_contract(tmp_path: Path, capsys) -> None:
    template = ROOT / "examples" / "enterprise" / "template_package"
    profile = ROOT / "examples" / "refinement" / "full-micro-architecture.yaml"

    review_exit = cli_main([
        "validate-template",
        "--template", str(template),
        "--template-type", "docx-bundle",
        "--template-repository", str(tmp_path / "review-repository"),
    ])
    review_result = json.loads(capsys.readouterr().out)
    passed_exit = cli_main([
        "validate-template",
        "--template", str(template),
        "--template-type", "docx-bundle",
        "--template-repository", str(tmp_path / "passed-repository"),
        "--refinement-profile", str(profile),
    ])
    passed_result = json.loads(capsys.readouterr().out)

    assert review_exit == 3
    assert review_result["status"] == "review_required"
    assert review_result["template_core_valid"] is True
    assert passed_exit == 0
    assert passed_result["status"] == "passed"
    assert passed_result["valid"] is True


def test_validate_template_cli_reports_core_state_for_invalid_refinement(tmp_path: Path, capsys) -> None:
    template = ROOT / "examples" / "enterprise" / "template_package"
    invalid_profile = tmp_path / "invalid-refinement.yaml"
    invalid_profile.write_text("refinement:\n  unknown_key: true\n", encoding="utf-8")

    exit_code = cli_main([
        "validate-template",
        "--template", str(template),
        "--template-type", "docx-bundle",
        "--template-repository", str(tmp_path / "invalid-repository"),
        "--refinement-profile", str(invalid_profile),
    ])
    result = json.loads(capsys.readouterr().out)

    assert exit_code == 4
    assert result["status"] == "blocked"
    assert result["valid"] is False
    assert result["template_core_valid"] is True
    assert result["refinement_coverage"]["provided"] is True
    assert any(issue["code"] == "invalid_refinement_profile" for issue in result["optional_issues"])
