from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path
from typing import Any, Dict

from docx.document import Document as DocumentObject
from docx.oxml.ns import qn
from docx.shared import Pt
from lxml import etree

from .docx_block_stream import DocxBlock


def extract_block_features(block: DocxBlock, document: DocumentObject) -> Dict[str, Any]:
    """Extract deterministic style, layout, content, and relationship facts."""

    if block.paragraph is not None:
        return _paragraph_features(block, document)
    if block.table is not None:
        return _table_features(block)
    return {
        "text": "",
        "style_features": {},
        "layout_features": {"has_page_break": block.has_page_break, "has_section_break": block.has_section_break},
        "content_features": {"xml_local_name": etree.QName(block.element).localname},
        "relationships": [],
        "content": None,
    }


def _paragraph_features(block: DocxBlock, document: DocumentObject) -> Dict[str, Any]:
    paragraph = block.paragraph
    assert paragraph is not None
    runs = list(paragraph.runs)
    weighted_lengths = [max(len(run.text or ""), 1) for run in runs]
    total_weight = sum(weighted_lengths) or 1
    fonts = Counter()
    sizes = Counter()
    bold_weight = 0
    italic_weight = 0
    run_signatures = []
    for run, weight in zip(runs, weighted_lengths):
        font_name = _effective_run_font_value(run, paragraph, document, "name") or ""
        effective_size = _effective_run_font_value(run, paragraph, document, "size")
        font_size = int(effective_size) if effective_size is not None else None
        bold = _effective_run_font_value(run, paragraph, document, "bold")
        italic = _effective_run_font_value(run, paragraph, document, "italic")
        if font_name:
            fonts[font_name] += weight
        if font_size is not None:
            sizes[font_size] += weight
        if bold is True:
            bold_weight += weight
        if italic is True:
            italic_weight += weight
        run_signatures.append((font_name, font_size, bold, italic, run.font.superscript, run.font.subscript))

    fmt = paragraph.paragraph_format
    style = paragraph.style
    relationship_facts = _relationship_facts(block, document)
    text = paragraph.text or ""
    has_drawing = _has_local(block.element, "drawing")
    has_formula = _has_local(block.element, "oMath") or _has_local(block.element, "oMathPara")
    has_field = _has_local(block.element, "fldChar") or _has_local(block.element, "instrText")
    style_features = {
        "style_id": getattr(style, "style_id", "") if style else "",
        "style_name": getattr(style, "name", "") if style else "",
        "run_count": len(runs),
        "dominant_font": fonts.most_common(1)[0][0] if fonts else "",
        "dominant_font_size_emu": sizes.most_common(1)[0][0] if sizes else None,
        "bold_ratio": round(bold_weight / total_weight, 4),
        "italic_ratio": round(italic_weight / total_weight, 4),
        "uniform_run_format": len(set(run_signatures)) <= 1,
    }
    layout_features = {
        "alignment": _json_value(_effective_paragraph_alignment(paragraph)),
        "left_indent": _length(fmt.left_indent),
        "first_line_indent": _length(fmt.first_line_indent),
        "space_before": _length(fmt.space_before),
        "space_after": _length(fmt.space_after),
        "line_spacing": _length(fmt.line_spacing),
        "keep_with_next": fmt.keep_with_next,
        "keep_together": fmt.keep_together,
        "page_break_before": fmt.page_break_before,
        "has_page_break": block.has_page_break,
        "has_section_break": block.has_section_break,
        "outline_level": _paragraph_outline_level(paragraph),
        "numbering_level": _paragraph_numbering_level(paragraph),
    }
    content_features = {
        "has_image": bool(relationship_facts),
        "image_count": len(relationship_facts),
        "has_drawing": has_drawing,
        "has_formula": has_formula,
        "has_field": has_field,
        "is_empty": not text.strip() and not has_drawing and not has_formula,
        "text_length": len(text),
        "ends_with_sentence_punctuation": text.rstrip().endswith(("。", ".", "！", "!", "？", "?", "；", ";")),
    }
    return {
        "text": text,
        "style_features": style_features,
        "layout_features": layout_features,
        "content_features": content_features,
        "relationships": relationship_facts,
        "content": None,
    }


def _table_features(block: DocxBlock) -> Dict[str, Any]:
    table = block.table
    assert table is not None
    rows = [[cell.text for cell in row.cells] for row in table.rows]
    style = table.style
    spans: list[Dict[str, Any]] = []
    for row_index, row in enumerate(table.rows):
        for cell_index, cell in enumerate(row.cells):
            grid_span = next((element for element in cell._tc.iter() if etree.QName(element).localname == "gridSpan"), None)
            v_merge = next((element for element in cell._tc.iter() if etree.QName(element).localname == "vMerge"), None)
            if grid_span is not None or v_merge is not None:
                spans.append(
                    {
                        "row": row_index,
                        "column": cell_index,
                        "grid_span": _attribute_local(grid_span, "val") if grid_span is not None else None,
                        "vertical_merge": _attribute_local(v_merge, "val") if v_merge is not None else None,
                    }
                )
    return {
        "text": "\n".join("\t".join(row) for row in rows),
        "style_features": {
            "style_id": getattr(style, "style_id", "") if style else "",
            "style_name": getattr(style, "name", "") if style else "",
        },
        "layout_features": {"has_page_break": block.has_page_break, "has_section_break": block.has_section_break},
        "content_features": {
            "row_count": len(rows),
            "column_count": max((len(row) for row in rows), default=0),
            "merged_cells": spans,
            "has_header_candidate": bool(rows and any(value.strip() for value in rows[0])),
        },
        "relationships": [],
        "content": rows,
    }


def _relationship_facts(block: DocxBlock, document: DocumentObject) -> list[Dict[str, Any]]:
    facts: list[Dict[str, Any]] = []
    extents = [element for element in block.element.iter() if etree.QName(element).localname == "extent"]
    for index, relationship_id in enumerate(block.source_ref.relationship_ids):
        relationship = document.part.rels.get(relationship_id)
        if relationship is None or "image" not in str(relationship.reltype):
            continue
        part = relationship.target_part
        blob = bytes(getattr(part, "blob", b""))
        extent = extents[index] if index < len(extents) else None
        facts.append(
            {
                "relationship_id": relationship_id,
                "relationship_type": str(relationship.reltype),
                "target_ref": str(relationship.target_ref),
                "content_type": str(getattr(part, "content_type", "")),
                "image_format": Path(str(relationship.target_ref)).suffix.lower().lstrip("."),
                "resource_sha256": f"sha256:{hashlib.sha256(blob).hexdigest()}",
                "size_bytes": len(blob),
                "width_emu": int(_attribute_local(extent, "cx") or 0) if extent is not None else None,
                "height_emu": int(_attribute_local(extent, "cy") or 0) if extent is not None else None,
                "placement": "anchor" if _has_local(block.element, "anchor") else "inline",
            }
        )
    return facts


def _has_local(element: Any, local_name: str) -> bool:
    return any(etree.QName(descendant).localname == local_name for descendant in element.iter())


def _attribute_local(element: Any, local_name: str) -> str | None:
    if element is None:
        return None
    for key, value in element.attrib.items():
        if etree.QName(key).localname == local_name:
            return str(value)
    return None


def _length(value: Any) -> int | float | None:
    if value is None:
        return None
    if isinstance(value, float):
        return value
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _json_value(value: Any) -> int | str | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return str(value)


def _paragraph_outline_level(paragraph) -> int | None:
    direct = _xml_level(getattr(paragraph._p, "pPr", None), "outlineLvl")
    if direct is not None:
        return direct if 0 <= direct <= 8 else None
    current = paragraph.style
    seen: set[str] = set()
    while current is not None:
        style_id = str(getattr(current, "style_id", "") or id(current))
        if style_id in seen:
            break
        seen.add(style_id)
        level = _xml_level(getattr(current.element, "pPr", None), "outlineLvl")
        if level is not None:
            return level if 0 <= level <= 8 else None
        current = getattr(current, "base_style", None)
    return None


def _paragraph_numbering_level(paragraph) -> int | None:
    direct = _xml_level(getattr(paragraph._p, "pPr", None), "ilvl", container="numPr")
    if direct is not None:
        return direct
    current = paragraph.style
    seen: set[str] = set()
    while current is not None:
        style_id = str(getattr(current, "style_id", "") or id(current))
        if style_id in seen:
            break
        seen.add(style_id)
        level = _xml_level(getattr(current.element, "pPr", None), "ilvl", container="numPr")
        if level is not None:
            return level
        current = getattr(current, "base_style", None)
    return None


def _effective_run_font_value(run, paragraph, document: DocumentObject, attribute: str) -> Any:
    direct = getattr(run.font, attribute)
    if direct is not None:
        return direct
    for style in (_style_chain(getattr(run, "style", None)), _style_chain(paragraph.style)):
        for current in style:
            value = getattr(current.font, attribute)
            if value is not None:
                return value
    return _doc_default_run_value(document, attribute)


def _effective_paragraph_alignment(paragraph) -> Any:
    direct = paragraph.paragraph_format.alignment
    if direct is not None:
        return direct
    for style in _style_chain(paragraph.style):
        value = style.paragraph_format.alignment
        if value is not None:
            return value
    return None


def _style_chain(style) -> list[Any]:
    chain: list[Any] = []
    seen: set[str] = set()
    current = style
    while current is not None:
        style_id = str(getattr(current, "style_id", "") or id(current))
        if style_id in seen:
            break
        seen.add(style_id)
        chain.append(current)
        current = getattr(current, "base_style", None)
    return chain


def _doc_default_run_value(document: DocumentObject, attribute: str) -> Any:
    r_pr = document.styles.element.find("./" + qn("w:docDefaults") + "/" + qn("w:rPrDefault") + "/" + qn("w:rPr"))
    if r_pr is None:
        return None
    if attribute == "size":
        element = r_pr.find(qn("w:sz"))
        try:
            return Pt(int(element.get(qn("w:val"))) / 2) if element is not None else None
        except (TypeError, ValueError):
            return None
    if attribute in {"bold", "italic"}:
        element = r_pr.find(qn("w:b" if attribute == "bold" else "w:i"))
        if element is None:
            return None
        return str(element.get(qn("w:val"), "1")).lower() not in {"0", "false", "off", "no"}
    if attribute == "name":
        element = r_pr.find(qn("w:rFonts"))
        if element is None:
            return None
        return element.get(qn("w:ascii")) or element.get(qn("w:hAnsi")) or element.get(qn("w:eastAsia"))
    return None


def _xml_level(p_pr, name: str, *, container: str | None = None) -> int | None:
    if p_pr is None:
        return None
    parent = p_pr.find(qn(f"w:{container}")) if container else p_pr
    element = parent.find(qn(f"w:{name}")) if parent is not None else None
    if element is None:
        return None
    try:
        return int(element.get(qn("w:val")))
    except (TypeError, ValueError):
        return None
