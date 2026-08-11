from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from docx import Document
from docx.image.exceptions import UnrecognizedImageError
from docx.image.image import Image as DocxImage
from lxml import etree


def validate_layout(path: str | Path, *, min_effective_dpi: int = 150) -> Dict[str, Any]:
    """Run backend-independent structural layout checks; rendered checks stay explicit."""

    document = Document(str(path))
    issues: list[Dict[str, Any]] = []
    repeated_headers = 0
    for table_index, table in enumerate(document.tables):
        if table.rows:
            header = any(etree.QName(node).localname == "tblHeader" for node in table.rows[0]._tr.iter())
            repeated_headers += int(header)
            if len(table.rows) > 25 and not header:
                issues.append({"code": "long_table_header_not_repeated", "table_index": table_index, "severity": "warning", "blocking": False})
    oversized_images = 0
    low_dpi_images = 0
    exact_height_inline_images = 0
    affected_images: list[Dict[str, Any]] = []
    for paragraph_index, paragraph in enumerate(document.paragraphs):
        inline_count = sum(1 for node in paragraph._p.iter() if etree.QName(node).localname == "inline")
        spacing = next((node for node in paragraph._p.iter() if etree.QName(node).localname == "spacing"), None)
        line_rule = _attr(spacing, "lineRule") if spacing is not None else None
        if inline_count and str(line_rule).casefold() == "exact":
            exact_height_inline_images += inline_count
            affected_images.append({
                "paragraph_index": paragraph_index, "inline_image_count": inline_count,
                "line_rule": line_rule, "line": _attr(spacing, "line"),
            })
            issues.append({
                "code": "inline_image_exact_line_height_clip_risk", "paragraph_index": paragraph_index,
                "image_count": inline_count, "severity": "error", "blocking": True,
            })
        for extent in (node for node in paragraph._p.iter() if etree.QName(node).localname == "extent"):
            width = int(_attr(extent, "cx") or 0)
            if width > int(7.5 * 914400):
                oversized_images += 1
                issues.append({"code": "image_exceeds_safe_page_width", "paragraph_index": paragraph_index, "width_emu": width, "severity": "error", "blocking": True})
        for blip in (node for node in paragraph._p.iter() if etree.QName(node).localname == "blip"):
            relationship_id = _attr(blip, "embed")
            part = document.part.related_parts.get(relationship_id or "")
            extent = next((node for node in paragraph._p.iter() if etree.QName(node).localname == "extent"), None)
            width = int(_attr(extent, "cx") or 0) if extent is not None else 0
            height = int(_attr(extent, "cy") or 0) if extent is not None else 0
            if part is None or width <= 0 or height <= 0:
                continue
            try:
                image = DocxImage.from_blob(bytes(part.blob))
                effective_dpi = min(int(image.px_width) / (width / 914400), int(image.px_height) / (height / 914400))
            except (UnrecognizedImageError, ValueError, TypeError, AttributeError, ZeroDivisionError):
                continue
            if effective_dpi < min_effective_dpi:
                low_dpi_images += 1
                issues.append({"code": "image_low_effective_dpi", "paragraph_index": paragraph_index, "effective_dpi": round(effective_dpi, 2), "minimum_dpi": min_effective_dpi, "severity": "warning", "blocking": False})
    section_details = _section_details(document)
    return {
        "schema_version": "layout-validation-report-v1",
        "status": "failed" if any(item["blocking"] for item in issues) else ("review_required" if issues else "passed"),
        "metrics": {
            "section_count": len(document.sections),
            "table_count": len(document.tables),
            "tables_with_repeated_header": repeated_headers,
            "oversized_image_count": oversized_images,
            "low_dpi_image_count": low_dpi_images,
            "exact_height_inline_image_count": exact_height_inline_images,
            "min_effective_dpi_policy": min_effective_dpi,
        },
        "sections": section_details,
        "affected_images": affected_images,
        "rendered_page_checks": {"status": "not_run", "reason": "No rendered PDF was supplied to this structural gate."},
        "issues": issues,
    }


def _section_details(document: Any) -> list[Dict[str, Any]]:
    details: list[Dict[str, Any]] = []
    for index, section in enumerate(document.sections):
        sect_pr = section._sectPr
        number = next((node for node in sect_pr if etree.QName(node).localname == "pgNumType"), None)
        break_node = next((node for node in sect_pr if etree.QName(node).localname == "type"), None)
        details.append({
            "index": index,
            "role": "cover" if index == 0 else ("front_matter" if index == 1 else "body"),
            "page_number_format": (_attr(number, "fmt") or "decimal") if number is not None else None,
            "page_number_start": int(_attr(number, "start")) if number is not None and str(_attr(number, "start") or "").isdigit() else None,
            "break_type": (_attr(break_node, "val") or "nextPage") if break_node is not None else "nextPage",
            "different_first_page": bool(section.different_first_page_header_footer),
            "different_odd_even": bool(document.settings.odd_and_even_pages_header_footer),
            "link_to_previous": {
                "header": bool(section.header.is_linked_to_previous),
                "header_even": bool(section.even_page_header.is_linked_to_previous),
                "header_first": bool(section.first_page_header.is_linked_to_previous),
                "footer": bool(section.footer.is_linked_to_previous),
                "footer_even": bool(section.even_page_footer.is_linked_to_previous),
                "footer_first": bool(section.first_page_footer.is_linked_to_previous),
            },
        })
    return details


def _attr(element: Any, name: str) -> str | None:
    for key, value in element.attrib.items():
        if etree.QName(key).localname == name:
            return str(value)
    return None
