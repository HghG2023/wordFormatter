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
    for paragraph_index, paragraph in enumerate(document.paragraphs):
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
    return {
        "schema_version": "layout-validation-report-v1",
        "status": "failed" if any(item["blocking"] for item in issues) else ("review_required" if issues else "passed"),
        "metrics": {
            "section_count": len(document.sections),
            "table_count": len(document.tables),
            "tables_with_repeated_header": repeated_headers,
            "oversized_image_count": oversized_images,
            "low_dpi_image_count": low_dpi_images,
            "min_effective_dpi_policy": min_effective_dpi,
        },
        "rendered_page_checks": {"status": "not_run", "reason": "No rendered PDF was supplied to this structural gate."},
        "issues": issues,
    }


def _attr(element: Any, name: str) -> str | None:
    for key, value in element.attrib.items():
        if etree.QName(key).localname == name:
            return str(value)
    return None
