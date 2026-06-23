from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

from .profile import TemplateBundle, TemplateProfile
from .validator import validate_json_profile_data
from document_engine.template_style.anchor_mapping import StyleAnchorMapping
from document_engine.template_style.builder import DEFAULT_REQUIRED_SEMANTIC_IDS, build_template_anchors
from document_engine.template_style.repository import TemplateRepository


DEFAULT_TEMPLATE_DIR = Path("FormatProcess") / "tamplates"


def load_template_profile(path: str | Path) -> TemplateProfile:
    return load_template_bundle(path).profile


def load_default_template_bundle(
    project_root: str | Path | None = None,
    template_repository: str | Path = "template_repository",
) -> TemplateBundle:
    root = Path(project_root or ".").resolve()
    return load_template_bundle(root / DEFAULT_TEMPLATE_DIR, template_type="docx-bundle", template_repository=template_repository)


def load_template_bundle(
    path: str | Path | None = None,
    template_type: str = "auto",
    project_root: str | Path | None = None,
    template_repository: str | Path = "template_repository",
) -> TemplateBundle:
    if path is None:
        return load_default_template_bundle(project_root, template_repository=template_repository)

    if template_type == "template-uid" or (isinstance(path, str) and path.startswith("tpl_")):
        return _load_template_uid(str(path), template_repository)

    source = Path(path)
    if not source.is_absolute() and project_root:
        source = Path(project_root) / source
    source = source.resolve()

    resolved_type = template_type
    if resolved_type == "auto":
        resolved_type = "docx-bundle" if source.is_dir() else "json-profile"

    if resolved_type == "docx-bundle":
        return _load_docx_bundle(source, template_repository=template_repository)
    if resolved_type == "json-profile":
        return _load_json_profile(source)
    raise ValueError(f"Unsupported template type: {template_type}")


def _load_docx_bundle(source: Path, template_repository: str | Path = "template_repository") -> TemplateBundle:
    if not source.exists() or not source.is_dir():
        raise FileNotFoundError(f"Template bundle directory does not exist: {source}")

    template_docx = _find_template_docx(source)
    style_mapping = _read_json(source / "styles.json") if (source / "styles.json").exists() else {}
    reflection = _read_json(source / "reflection.json") if (source / "reflection.json").exists() else {}

    if (source / "template_profile.json").exists():
        data = _read_json(source / "template_profile.json")
    else:
        data = _profile_from_legacy_bundle(source, style_mapping)

    for name in ["numbering", "layout", "toc", "header_footer", "validation_rules"]:
        part = source / f"{name}.json"
        if part.exists():
            data[name] = _read_json(part)

    data.setdefault("styles", {}).update(
        {key: value for key, value in normalize_legacy_styles_json(style_mapping).items() if key not in data.get("styles", {})}
    )
    _fill_profile_defaults(data)
    bundle = TemplateBundle(
        profile=TemplateProfile.from_dict(data),
        template_docx=template_docx,
        style_mapping=style_mapping,
        reflection=reflection,
        source_type="docx-bundle",
        source_path=source,
    )
    try:
        result = build_template_anchors(template_docx, repository_root=template_repository, required_semantic_ids=DEFAULT_REQUIRED_SEMANTIC_IDS)
        bundle.template_uid = result["template_uid"]
        bundle.anchor_mapping = result["mapping"]
        bundle.anchor_mapping_path = Path(result["mapping_path"])
        bundle.validation_report_path = Path(result["validation_report_path"])
    except Exception:
        # Keep legacy docx-bundle behavior available; callers still receive validation failures
        # through the explicit build-template command.
        pass
    return bundle


def _load_template_uid(template_uid: str, template_repository: str | Path) -> TemplateBundle:
    repository = TemplateRepository(template_repository)
    mapping = repository.load_mapping(template_uid)
    source_docx = repository.source_docx_path(template_uid)
    profile = TemplateProfile(
        name=template_uid,
        version="anchor-mapping-v1",
        styles={semantic_id: ",".join(anchor.style_candidates()) for semantic_id, anchor in mapping.anchors.items()},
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


def normalize_legacy_styles_json(data: Dict[str, Any]) -> Dict[str, str]:
    normalized: Dict[str, str] = {}
    semantic_map = {
        "heading_1": "heading.level_1",
        "heading_2": "heading.level_2",
        "heading_3": "heading.level_3",
        "heading_4": "heading.level_4",
        "heading_5": "heading.level_5",
        "heading_6": "heading.level_6",
        "paragraph": "paragraph.normal",
        "table": "caption.table",
        "image": "caption.figure",
        "figure": "caption.figure",
        "formula": "caption.formula",
    }
    for value in data.values():
        if not isinstance(value, list) or len(value) < 3:
            continue
        style_name = str(value[0])
        semantic = value[2]
        logical_key = semantic_map.get(str(semantic))
        if logical_key and style_name:
            normalized[logical_key] = _append_builtin_candidates(logical_key, style_name)
    return normalized


def _append_builtin_candidates(logical_key: str, style_name: str) -> str:
    additions = {
        "heading.level_1": ["Heading 1"],
        "heading.level_2": ["Heading 2"],
        "heading.level_3": ["Heading 3"],
        "heading.level_4": ["Heading 4"],
        "heading.level_5": ["Heading 5"],
        "heading.level_6": ["Heading 6"],
        "paragraph.normal": ["Normal"],
        "caption.figure": ["Caption"],
        "caption.table": ["Caption"],
        "caption.formula": ["Caption"],
    }
    candidates = [part.strip() for part in style_name.replace("，", ",").split(",") if part.strip()]
    for candidate in additions.get(logical_key, []):
        if candidate not in candidates:
            candidates.append(candidate)
    return ",".join(candidates)


def _profile_from_legacy_bundle(source: Path, style_mapping: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "name": source.name,
        "version": "legacy-bundle-v1",
        "styles": normalize_legacy_styles_json(style_mapping),
        "numbering": {
            "heading_formats": {"1": "{n}", "2": "{n}", "3": "{n}"},
            "asset_formats": {"figure": "图{n}", "table": "表{n}", "formula": "({n})"},
            "reset_assets_by_chapter": True,
        },
        "layout": {
            "page_break_before_heading_1": False,
            "keep_heading_with_next": True,
            "keep_caption_with_asset": True,
            "fit_images_to_page_width": True,
            "max_image_width_inches": 6.0,
            "repeat_table_header": True,
            "insert_toc": False,
        },
        "toc": {"enabled": False, "levels": "1-3"},
        "header_footer": {"enabled": False, "source": "template_docx"},
        "validation_rules": {
            "require_toc": False,
            "require_header_footer": False,
            "fail_on_missing_style": False,
        },
    }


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
    for name in ("template.docx", "tamplate.docx"):
        candidate = source / name
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"Template bundle must contain template.docx or tamplate.docx: {source}")


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))
