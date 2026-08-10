from __future__ import annotations

from typing import Any, Dict

from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from lxml import etree


_STYLE_TYPES = {
    "paragraph": WD_STYLE_TYPE.PARAGRAPH,
    "character": WD_STYLE_TYPE.CHARACTER,
    "table": WD_STYLE_TYPE.TABLE,
}
_ALIGNMENTS = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
    "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
}
_TAB_LEADERS = {
    "none": WD_TAB_LEADER.SPACES,
    "dot": WD_TAB_LEADER.DOTS,
    "dash": WD_TAB_LEADER.DASHES,
    "line": WD_TAB_LEADER.LINES,
}


def ensure_configured_fallback_styles(document: Any, style_bindings: Dict[str, Any]) -> Dict[str, Any]:
    """Materialize only styles whose exact template binding was unavailable."""

    generated: list[str] = []
    reused: list[str] = []
    normalized: list[str] = []
    for binding in style_bindings.get("bindings", []):
        if binding.get("binding_source") != "configured_fallback":
            continue
        spec = dict(binding.get("fallback_style") or {})
        style_id = str(binding.get("style_id", ""))
        style_name = str(binding.get("style_name", ""))
        existing_by_id = [style for style in document.styles if style.style_id == style_id]
        existing_by_name = [style for style in document.styles if style.name == style_name]
        # python-docx may create a fresh proxy for the same style element on
        # each collection traversal; compare the underlying XML identity.
        candidates = {id(style._element): style for style in existing_by_id + existing_by_name}
        if len(candidates) > 1:
            raise ValueError(f"Fallback style identity is ambiguous: {style_id}/{style_name}")
        if candidates:
            style = next(iter(candidates.values()))
            if style.style_id != style_id or style.name != style_name:
                raise ValueError(f"Fallback style collides with an existing style: {style_id}/{style_name}")
            style_type = str(spec.get("style_type", "paragraph"))
            if style_type not in _STYLE_TYPES or style.type != _STYLE_TYPES[style_type]:
                raise ValueError(f"Fallback style type collides with an existing style: {style_id}/{style_type}")
            _apply_based_on(document, style, str(spec.get("based_on", "")))
            _apply_font(style, dict(spec.get("font") or {}))
            if style_type == "paragraph":
                _apply_paragraph(style, dict(spec.get("paragraph") or {}))
            reused.append(style_id)
            normalized.append(style_id)
            continue
        style_type = str(spec.get("style_type", "paragraph"))
        if style_type not in _STYLE_TYPES:
            raise ValueError(f"Unsupported fallback style type: {style_type}")
        style = document.styles.add_style(style_name, _STYLE_TYPES[style_type])
        style._element.set(qn("w:styleId"), style_id)
        _apply_based_on(document, style, str(spec.get("based_on", "")))
        _apply_font(style, dict(spec.get("font") or {}))
        if style_type == "paragraph":
            _apply_paragraph(style, dict(spec.get("paragraph") or {}))
        generated.append(style_id)
    return {
        "schema_version": "fallback-style-report-v1",
        "status": "written" if generated else "reused",
        "generated": sorted(generated),
        "reused": sorted(reused),
        "normalized": sorted(normalized),
    }


def _apply_based_on(document: Any, style: Any, requested: str) -> None:
    if not requested:
        return
    matches = [item for item in document.styles if item.style_id == requested or item.name == requested]
    unique = {id(item._element): item for item in matches}
    if len(unique) != 1:
        raise ValueError(f"Fallback based_on style is not uniquely available: {requested}")
    base = next(iter(unique.values()))
    if base._element is style._element:
        raise ValueError(f"Fallback style cannot be based on itself: {requested}")
    style.base_style = base


def _apply_font(style: Any, value: Dict[str, Any]) -> None:
    fonts = dict(value.get("fonts") or {})
    if fonts.get("ascii") or fonts.get("hAnsi"):
        style.font.name = str(fonts.get("ascii") or fonts.get("hAnsi"))
    if value.get("size_pt") is not None:
        style.font.size = Pt(float(value["size_pt"]))
    for key in ("bold", "italic"):
        if key in value:
            setattr(style.font, key, bool(value[key]))
    rpr = style._element.get_or_add_rPr()
    rfonts = next((child for child in rpr if etree.QName(child).localname == "rFonts"), None)
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for slot in ("ascii", "hAnsi", "eastAsia", "cs"):
        if fonts.get(slot):
            rfonts.set(qn(f"w:{slot}"), str(fonts[slot]))


def _apply_paragraph(style: Any, value: Dict[str, Any]) -> None:
    paragraph = style.paragraph_format
    if value.get("alignment") in _ALIGNMENTS:
        style._element.get_or_add_pPr()
        paragraph.alignment = _ALIGNMENTS[str(value["alignment"])]
    for source, target in (
        ("left_indent_pt", "left_indent"), ("right_indent_pt", "right_indent"),
        ("first_line_indent_pt", "first_line_indent"), ("space_before_pt", "space_before"),
        ("space_after_pt", "space_after"),
    ):
        if value.get(source) is not None:
            setattr(paragraph, target, Pt(float(value[source])))
    if value.get("line_spacing") is not None:
        paragraph.line_spacing = float(value["line_spacing"])
    for key in ("keep_with_next", "keep_together", "page_break_before", "widow_control"):
        if key in value:
            setattr(paragraph, key, bool(value[key]))
    if value.get("tab_stop_pt") is not None:
        paragraph.tab_stops.add_tab_stop(
            Pt(float(value["tab_stop_pt"])),
            WD_TAB_ALIGNMENT.RIGHT,
            _TAB_LEADERS.get(str(value.get("tab_leader", "none")), WD_TAB_LEADER.SPACES),
        )
