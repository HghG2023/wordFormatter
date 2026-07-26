from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

from document_engine.recognition.providers.base import StructureDecisionProvider

from .profile import TemplateBundle, TemplateProfile
from .validator import validate_json_profile_data
from document_engine.template_style.anchor_mapping import StyleAnchorMapping
from document_engine.template_style.anchor_detector import style_key_for_semantic_id
from document_engine.template_style.builder import build_template_anchors
from document_engine.template_style.repository import TemplateRepository


DEFAULT_TEMPLATE_PROFILE = Path("examples") / "templates" / "default" / "template_profile.json"


def load_template_profile(path: str | Path) -> TemplateProfile:
    return load_template_bundle(path).profile


def load_default_template_bundle(
    project_root: str | Path | None = None,
    template_repository: str | Path = "template_repository",
    decision_provider: StructureDecisionProvider | None = None,
) -> TemplateBundle:
    root = Path(project_root or ".").resolve()
    return load_template_bundle(
        root / DEFAULT_TEMPLATE_PROFILE,
        template_type="json-profile",
        template_repository=template_repository,
        decision_provider=decision_provider,
    )


def load_template_bundle(
    path: str | Path | None = None,
    template_type: str = "auto",
    project_root: str | Path | None = None,
    template_repository: str | Path = "template_repository",
    decision_provider: StructureDecisionProvider | None = None,
) -> TemplateBundle:
    if path is None:
        return load_default_template_bundle(
            project_root,
            template_repository=template_repository,
            decision_provider=decision_provider,
        )

    if template_type == "template-uid" or (isinstance(path, str) and path.startswith("tpl_")):
        return _load_template_uid(str(path), template_repository)

    source = Path(path)
    if not source.is_absolute() and project_root:
        source = Path(project_root) / source
    source = source.resolve()

    resolved_type = template_type
    if resolved_type == "auto":
        resolved_type = "docx-bundle" if source.is_dir() else ("docx-template" if source.suffix.lower() == ".docx" else "json-profile")

    if resolved_type == "docx-bundle":
        return _load_docx_bundle(
            source,
            template_repository=template_repository,
            decision_provider=decision_provider,
        )
    if resolved_type == "docx-template":
        return _load_docx_template(
            source,
            template_repository=template_repository,
            decision_provider=decision_provider,
        )
    if resolved_type == "json-profile":
        return _load_json_profile(source)
    raise ValueError(f"Unsupported template type: {template_type}")


def _load_docx_bundle(
    source: Path,
    template_repository: str | Path = "template_repository",
    decision_provider: StructureDecisionProvider | None = None,
) -> TemplateBundle:
    if not source.exists() or not source.is_dir():
        raise FileNotFoundError(f"Template bundle directory does not exist: {source}")

    template_docx = _find_template_docx(source)
    profile_path = source / "template_profile.json"
    if not profile_path.exists():
        raise FileNotFoundError(f"Template bundle must contain template_profile.json: {source}")
    data = _read_json(profile_path)

    for name in ["numbering", "layout", "toc", "header_footer", "validation_rules"]:
        part = source / f"{name}.json"
        if part.exists():
            data[name] = _read_json(part)

    _fill_profile_defaults(data)
    bundle = TemplateBundle(
        profile=TemplateProfile.from_dict(data),
        template_docx=template_docx,
        source_type="docx-bundle",
        source_path=source,
    )
    result = build_template_anchors(
        template_docx,
        repository_root=template_repository,
        decision_provider=decision_provider,
    )
    bundle.template_uid = result["template_uid"]
    bundle.anchor_mapping = result["mapping"]
    bundle.anchor_mapping_path = Path(result["mapping_path"])
    bundle.validation_report_path = Path(result["validation_report_path"])
    return bundle


def _load_template_uid(template_uid: str, template_repository: str | Path) -> TemplateBundle:
    repository = TemplateRepository(template_repository)
    mapping = repository.load_mapping(template_uid)
    source_docx = repository.source_docx_path(template_uid)
    profile = TemplateProfile(
        name=template_uid,
        version="anchor-mapping-v3",
        styles={
            style_key_for_semantic_id(semantic_id): anchor.style_id or anchor.style_name
            for semantic_id, anchor in mapping.anchors.items()
            if anchor.style_id or anchor.style_name
        },
    )
    return TemplateBundle(
        profile=profile,
        template_docx=source_docx,
        source_type="template-repository",
        source_path=repository.package_dir(template_uid),
        template_uid=template_uid,
        anchor_mapping=mapping,
        anchor_mapping_path=repository.mapping_path(template_uid),
        validation_report_path=repository.validation_report_path(template_uid),
    )


def _load_docx_template(
    source: Path,
    *,
    template_repository: str | Path,
    decision_provider: StructureDecisionProvider | None,
) -> TemplateBundle:
    if not source.exists() or not source.is_file() or source.suffix.lower() != ".docx":
        raise FileNotFoundError(f"DOCX template does not exist: {source}")
    result = build_template_anchors(
        source,
        repository_root=template_repository,
        decision_provider=decision_provider,
    )
    mapping = result["mapping"]
    styles = {
        style_key_for_semantic_id(semantic_id): anchor.style_id or anchor.style_name
        for semantic_id, anchor in mapping.anchors.items()
        if anchor.style_id or anchor.style_name
    }
    profile = TemplateProfile(
        name=source.stem,
        version="content-anchor-v3",
        styles=styles,
        numbering={
            "heading_formats": {str(level): "{n}" for level in range(1, 7)},
            "asset_formats": {"figure": "图{n}", "table": "表{n}", "formula": "({n})"},
            "reset_assets_by_chapter": True,
        },
        # A DOCX template is already the layout authority. Optional layout
        # operations must be explicitly requested by a profile instead of
        # being invented for a standalone formatted document. Paragraph and
        # table styles carry their own keep/alignment/spacing behavior, while
        # image extents remain source content unless the template declares a
        # resizing policy.
        layout={},
        toc={"enabled": False, "levels": "1-6"},
        header_footer={"enabled": False, "source": "none"},
        validation_rules={"require_toc": False, "require_header_footer": False, "fail_on_missing_style": True},
    )
    return TemplateBundle(
        profile=profile,
        template_docx=source,
        source_type="docx-template",
        source_path=source,
        template_uid=result["template_uid"],
        anchor_mapping=mapping,
        anchor_mapping_path=Path(result["mapping_path"]),
        validation_report_path=Path(result["validation_report_path"]),
    )
def _load_json_profile(source: Path) -> TemplateBundle:
    if not source.exists() or not source.is_file():
        raise FileNotFoundError(f"JSON template profile does not exist: {source}")
    data = _read_json(source)
    issues = validate_json_profile_data(data)
    if issues:
        details = "; ".join(f"{issue['path']}: {issue['message']}" for issue in issues)
        raise ValueError(f"Invalid JSON template profile: {details}")
    return TemplateBundle(
        profile=TemplateProfile.from_dict(data),
        source_type="json-profile",
        source_path=source,
    )


def _fill_profile_defaults(data: Dict[str, Any]) -> None:
    data.setdefault("name", "default")
    data.setdefault("version", "1.0")
    data.setdefault("styles", {})
    data.setdefault("numbering", {})
    data.setdefault("layout", {})
    data.setdefault("toc", {})
    data.setdefault("header_footer", {})
    data.setdefault("validation_rules", {})
    styles = data["styles"]
    styles.setdefault("document_title", "Title")
    for level in range(1, 7):
        styles.setdefault(f"heading.level_{level}", f"Heading {level}")
    styles.setdefault("paragraph.normal", "Normal")
    styles.setdefault("figure.container", styles.get("paragraph.normal", "Normal"))
    styles.setdefault("caption.formula", "Caption")
    styles.setdefault("table.normal", "Table Grid")
    styles.setdefault("reference.normal", styles.get("paragraph.normal", "Normal"))
    styles.setdefault("appendix.normal", styles.get("heading.level_1", "Heading 1"))
    data["numbering"].setdefault("heading_formats", {"1": "{n}", "2": "{n}", "3": "{n}"})
    data["numbering"].setdefault("asset_formats", {"figure": "图{n}", "table": "表{n}", "formula": "({n})"})
    data["numbering"].setdefault("reset_assets_by_chapter", True)
    data["layout"].setdefault("page_break_before_heading_1", False)
    data["layout"].setdefault("keep_heading_with_next", True)
    data["layout"].setdefault("keep_caption_with_asset", True)
    data["layout"].setdefault("fit_images_to_page_width", True)
    data["layout"].setdefault("max_image_width_inches", 6.0)
    data["layout"].setdefault("repeat_table_header", True)
    data["layout"].setdefault("insert_toc", False)
    data["toc"].setdefault("enabled", False)
    data["toc"].setdefault("levels", "1-3")
    data["header_footer"].setdefault("enabled", False)
    data["header_footer"].setdefault("source", "template_docx")
    data["validation_rules"].setdefault("require_toc", False)
    data["validation_rules"].setdefault("require_header_footer", False)
    data["validation_rules"].setdefault("fail_on_missing_style", False)


def _find_template_docx(source: Path) -> Path:
    candidate = source / "template.docx"
    if candidate.exists():
        return candidate
    raise FileNotFoundError(f"Template bundle must contain template.docx: {source}")


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))
