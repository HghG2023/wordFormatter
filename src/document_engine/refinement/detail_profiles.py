from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, Mapping


def default_heading_numbering_fallback() -> Dict[str, Any]:
    return {
        "enabled": True,
        "template_first": True,
        "levels": {
            str(level): {
                "start": 1,
                "number_format": "decimal",
                "level_text": ".".join(f"%{index}" for index in range(1, level + 1)),
                "suffix": "tab",
                "alignment": "left",
                "left_twips": 720 + (level - 1) * 360,
                "hanging_twips": 360,
                "tab_twips": 720 + (level - 1) * 360,
                "restart_after_level": level - 1 if level > 1 else None,
            }
            for level in range(1, 10)
        },
    }


def default_caption_profiles() -> Dict[str, Any]:
    return {
        "figure": {
            "label": "图",
            "sequence": "Figure",
            "mode": "chapter",
            "separator": "-",
            "chapter_level": 1,
            "number_format": "ARABIC",
            "style_role": "caption.figure",
            "position": "below",
        },
        "table": {
            "label": "表",
            "sequence": "Table",
            "mode": "chapter",
            "separator": "-",
            "chapter_level": 1,
            "number_format": "ARABIC",
            "style_role": "caption.table",
            "position": "above",
        },
        "formula": {
            "label": "式",
            "sequence": "Equation",
            "mode": "chapter",
            "separator": "-",
            "chapter_level": 1,
            "number_format": "ARABIC",
            "style_role": "caption.formula",
            "position": "right",
        },
    }


def default_toc_style_roles() -> Dict[str, str]:
    return {str(level): f"toc.level_{level}" for level in range(1, 10)}


def default_style_fallbacks() -> Dict[str, Any]:
    body_font = {"ascii": "Times New Roman", "hAnsi": "Times New Roman", "eastAsia": "宋体", "cs": "Times New Roman"}
    styles: Dict[str, Any] = {
        "heading.level_5": _style("WordFormatterHeading5", "WordFormatter Heading 5", 11, body_font, bold=True, keep_with_next=True),
        "heading.level_6": _style("WordFormatterHeading6", "WordFormatter Heading 6", 10.5, body_font, bold=True, keep_with_next=True),
        "figure.container": _style("WordFormatterFigureContainer", "WordFormatter Figure Container", 10.5, body_font, alignment="center", space_before_pt=6, space_after_pt=6, keep_with_next=True),
        "table.normal": {
            "style_id": "WordFormatterTableNormal",
            "style_name": "WordFormatter Table Normal",
            "style_type": "table",
            "based_on": "Normal Table",
            "font": {},
            "paragraph": {},
        },
        "toc.heading": _style("TOCHeading", "TOC Heading", 16, body_font, bold=True, alignment="center", space_after_pt=12),
        "caption.figure": _style("WordFormatterCaptionFigure", "WordFormatter Caption Figure", 10.5, body_font, alignment="center", keep_with_next=True),
        "caption.table": _style("WordFormatterCaptionTable", "WordFormatter Caption Table", 10.5, body_font, alignment="center", keep_with_next=True),
        "caption.formula": _style("WordFormatterCaptionFormula", "WordFormatter Caption Formula", 10.5, body_font, alignment="right", keep_with_next=True),
        "formula.normal": _style("WordFormatterFormula", "WordFormatter Formula", 10.5, body_font, alignment="center", keep_together=True),
        "paragraph.code": _style("WordFormatterCode", "WordFormatter Code", 9, {"ascii": "Consolas", "hAnsi": "Consolas", "eastAsia": "等线", "cs": "Consolas"}, keep_together=True),
        "paragraph.quote": _style("WordFormatterQuote", "WordFormatter Quote", 10.5, body_font, italic=True, left_indent_pt=18, right_indent_pt=18, space_before_pt=3, space_after_pt=3),
        "paragraph.note": _style("WordFormatterNote", "WordFormatter Note", 10.5, body_font, left_indent_pt=18, keep_together=True),
        "paragraph.warning": _style("WordFormatterWarning", "WordFormatter Warning", 10.5, body_font, bold=True, left_indent_pt=18, keep_together=True),
        "paragraph.conclusion": _style("WordFormatterConclusion", "WordFormatter Conclusion", 10.5, body_font, bold=True, keep_with_next=True),
        "paragraph.recommendation": _style("WordFormatterRecommendation", "WordFormatter Recommendation", 10.5, body_font, keep_together=True),
        "paragraph.example": _style("WordFormatterExample", "WordFormatter Example", 10.5, body_font, italic=True, left_indent_pt=18),
        "list.item": _style("WordFormatterListItem", "WordFormatter List Item", 10.5, body_font),
        "step": _style("WordFormatterStep", "WordFormatter Step", 10.5, body_font, keep_together=True),
        "clause": _style("WordFormatterClause", "WordFormatter Clause", 10.5, body_font),
        "bibliography.entry": _style("WordFormatterBibliography", "WordFormatter Bibliography", 10.5, body_font, left_indent_pt=18, first_line_indent_pt=-18),
        "appendix.heading": _style("WordFormatterAppendixHeading", "WordFormatter Appendix Heading", 16, body_font, bold=True, keep_with_next=True, page_break_before=True),
        "footnote.normal": _style("WordFormatterFootnote", "WordFormatter Footnote", 9, body_font),
        "endnote.normal": _style("WordFormatterEndnote", "WordFormatter Endnote", 9, body_font),
    }
    for level in range(1, 10):
        styles[f"toc.level_{level}"] = _style(
            f"TOC{level}", f"TOC {level}", 10.5 if level > 1 else 11,
            body_font, bold=level == 1, left_indent_pt=(level - 1) * 18,
            first_line_indent_pt=0, tab_stop_pt=414, tab_leader="dot",
            space_before_pt=0, space_after_pt=0,
        )
    return {"enabled": True, "template_first": True, "styles": styles}


def default_table_presets() -> Dict[str, Any]:
    return {
        "company": {"border_preset": "preserve", "horizontal_alignment": "auto", "vertical_alignment": "center"},
        "academic": {"border_preset": "preserve", "horizontal_alignment": "auto", "vertical_alignment": "center", "font_size_pt": 10.5},
        "three_line": {
            "border_preset": "three_line", "horizontal_alignment": "center", "vertical_alignment": "center",
            "header": {"bold": True, "bold_once": True, "max_cell_characters": 48},
        },
    }


def default_image_presets() -> Dict[str, Any]:
    return {
        "document": {"alignment": "preserve", "space_before_pt": None, "space_after_pt": None, "keep_with_next": None},
        "company": {"alignment": "center", "space_before_pt": 6, "space_after_pt": 6, "keep_with_next": True},
        "academic": {"alignment": "center", "space_before_pt": 6, "space_after_pt": 3, "keep_with_next": True},
    }


def merge_named_preset(
    value: Mapping[str, Any], presets: Mapping[str, Mapping[str, Any]], *, default_name: str,
) -> Dict[str, Any]:
    result = deepcopy(dict(value))
    name = str(result.get("preset", default_name))
    if name not in presets:
        raise ValueError(f"Unknown preset: {name}")
    merged = _deep_merge(dict(presets[name]), result)
    merged["preset"] = name
    return merged


def validate_style_fallbacks(value: Mapping[str, Any]) -> None:
    if not isinstance(value.get("enabled"), bool) or not isinstance(value.get("template_first"), bool):
        raise ValueError("refinement.style_fallbacks enabled/template_first must be boolean")
    if not value.get("template_first", True):
        raise ValueError("refinement.style_fallbacks.template_first must remain true")
    styles = value.get("styles")
    if not isinstance(styles, Mapping):
        raise ValueError("refinement.style_fallbacks.styles must be an object")
    style_ids: dict[str, str] = {}
    style_names: dict[str, str] = {}
    allowed_style_keys = {"style_id", "style_name", "style_type", "based_on", "font", "paragraph"}
    allowed_font_keys = {"fonts", "size_pt", "bold", "italic"}
    allowed_paragraph_keys = {
        "alignment", "left_indent_pt", "right_indent_pt", "first_line_indent_pt",
        "space_before_pt", "space_after_pt", "line_spacing", "keep_with_next",
        "keep_together", "page_break_before", "widow_control", "tab_stop_pt", "tab_leader",
    }
    for role, spec in styles.items():
        if not isinstance(spec, Mapping):
            raise ValueError(f"refinement.style_fallbacks.styles.{role} must be an object")
        unknown_style = sorted(set(spec) - allowed_style_keys)
        if unknown_style:
            raise ValueError(f"refinement.style_fallbacks.styles.{role} has unknown keys: {unknown_style}")
        for required in ("style_id", "style_name", "style_type"):
            if not str(spec.get(required, "")).strip():
                raise ValueError(f"refinement.style_fallbacks.styles.{role}.{required} is required")
        if spec.get("style_type") not in {"paragraph", "character", "table"}:
            raise ValueError(f"refinement.style_fallbacks.styles.{role}.style_type is invalid")
        font = spec.get("font", {})
        paragraph = spec.get("paragraph", {})
        if not isinstance(font, Mapping) or not isinstance(paragraph, Mapping):
            raise ValueError(f"refinement.style_fallbacks.styles.{role} font/paragraph must be objects")
        if font.get("size_pt") is not None and float(font["size_pt"]) <= 0:
            raise ValueError(f"refinement.style_fallbacks.styles.{role}.font.size_pt must be positive")
        if set(font) - allowed_font_keys or set(paragraph) - allowed_paragraph_keys:
            raise ValueError(f"refinement.style_fallbacks.styles.{role} contains unsupported font/paragraph properties")
        fonts = font.get("fonts", {})
        if not isinstance(fonts, Mapping) or set(fonts) - {"ascii", "hAnsi", "eastAsia", "cs"}:
            raise ValueError(f"refinement.style_fallbacks.styles.{role}.font.fonts is invalid")
        if paragraph.get("alignment") not in {None, "left", "center", "right", "justify"}:
            raise ValueError(f"refinement.style_fallbacks.styles.{role}.paragraph.alignment is invalid")
        if paragraph.get("tab_leader", "none") not in {"none", "dot", "dash", "line"}:
            raise ValueError(f"refinement.style_fallbacks.styles.{role}.paragraph.tab_leader is invalid")
        for key in ("keep_with_next", "keep_together", "page_break_before", "widow_control"):
            if key in paragraph and not isinstance(paragraph[key], bool):
                raise ValueError(f"refinement.style_fallbacks.styles.{role}.paragraph.{key} must be boolean")
        style_id = str(spec["style_id"])
        style_name = str(spec["style_name"])
        if style_id in style_ids and style_ids[style_id] != role:
            raise ValueError(f"Fallback style_id is shared by multiple roles: {style_id}")
        if style_name in style_names and style_names[style_name] != role:
            raise ValueError(f"Fallback style_name is shared by multiple roles: {style_name}")
        style_ids[style_id] = str(role)
        style_names[style_name] = str(role)


def _style(
    style_id: str, style_name: str, size_pt: float, fonts: Mapping[str, str], *,
    bold: bool = False, italic: bool = False, alignment: str | None = None, left_indent_pt: float | None = None,
    right_indent_pt: float | None = None,
    first_line_indent_pt: float | None = None, tab_stop_pt: float | None = None,
    tab_leader: str = "none", space_before_pt: float | None = None,
    space_after_pt: float | None = None, keep_with_next: bool | None = None,
    keep_together: bool | None = None, page_break_before: bool | None = None,
) -> Dict[str, Any]:
    paragraph = {
        key: value for key, value in {
            "alignment": alignment, "left_indent_pt": left_indent_pt,
            "right_indent_pt": right_indent_pt,
            "first_line_indent_pt": first_line_indent_pt, "tab_stop_pt": tab_stop_pt,
            "tab_leader": tab_leader, "space_before_pt": space_before_pt,
            "space_after_pt": space_after_pt, "keep_with_next": keep_with_next,
            "keep_together": keep_together, "page_break_before": page_break_before,
        }.items() if value is not None
    }
    return {
        "style_id": style_id,
        "style_name": style_name,
        "style_type": "paragraph",
        "based_on": "Normal",
        "font": {"fonts": dict(fonts), "size_pt": size_pt, "bold": bold, "italic": italic},
        "paragraph": paragraph,
    }


def _deep_merge(base: Mapping[str, Any], overlay: Mapping[str, Any]) -> Dict[str, Any]:
    result = deepcopy(dict(base))
    for key, value in overlay.items():
        if isinstance(value, Mapping) and isinstance(result.get(key), Mapping):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result
