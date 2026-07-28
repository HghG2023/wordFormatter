from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from document_engine.renderer.source_locator import SourceLocator
from document_engine.utils.errors import SourceReferenceError

from .base import execute_safely, first_source_ref


class SectionOperationHandler:
    capabilities = frozenset({"section.create", "section.restore", "page.numbering"})
    composable = False

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            if not isinstance(locator_or_indexes, SourceLocator):
                raise ValueError("Section operations require SourceLocator")
            locator = locator_or_indexes
            if operation.get("operation") == "section.configure_page_numbering":
                return _configure_page_numbering(operation, locator)
            table = locator.resolve(first_source_ref(operation), expected_kind="table", verify_fingerprint=False)
            element = table._tbl
            previous, following = element.getprevious(), element.getnext()
            if _paragraph_section_orientation(previous) == "portrait" and _paragraph_section_orientation(following) == "landscape":
                return {"status": "reused"}, {"section_delta": 0}, [{"kind": "section", "status": "reused"}]
            body = element.getparent()
            final_section = next((child for child in reversed(list(body)) if etree.QName(child).localname == "sectPr"), None)
            if final_section is None:
                raise SourceReferenceError("Document has no final section properties")
            portrait = deepcopy(final_section)
            _set_orientation(portrait, "portrait")
            landscape = deepcopy(final_section)
            _set_orientation(landscape, "landscape")
            before = _section_break_paragraph(portrait)
            after = _section_break_paragraph(landscape)
            index = body.index(element)
            body.insert(index, before)
            body.insert(index + 2, after)
            locator.register_generated(f"section:{operation.get('operation_id')}", (before, after))
            return {"status": "written", "restore_orientation": "portrait"}, {"section_delta": 2}, [{"kind": "section", "status": "written", "orientation": "landscape"}]

        return execute_safely(operation, run)


def _section_break_paragraph(section_properties: Any) -> Any:
    paragraph = OxmlElement("w:p")
    paragraph.set(qn("w:rsidR"), "F0F0F0F0")
    ppr = OxmlElement("w:pPr")
    break_type = next((child for child in section_properties if etree.QName(child).localname == "type"), None)
    if break_type is None:
        break_type = OxmlElement("w:type")
        section_properties.insert(0, break_type)
    break_type.set(qn("w:val"), "nextPage")
    ppr.append(section_properties)
    paragraph.append(ppr)
    return paragraph


def _configure_page_numbering(operation: Dict[str, Any], locator: SourceLocator):
    boundary = locator.resolve(first_source_ref(operation), expected_kind="paragraph", verify_fingerprint=False)
    element = boundary._p
    body = element.getparent()
    final_section = next((child for child in reversed(list(body)) if etree.QName(child).localname == "sectPr"), None)
    if final_section is None:
        raise SourceReferenceError("Document has no final section properties")
    value = dict(operation.get("value") or {})
    front_format = str(value.get("front_format", "lowerRoman"))
    front_start = max(1, int(value.get("front_start", 1)))
    body_format = str(value.get("body_format", "decimal"))
    body_start = max(1, int(value.get("body_start", 1)))
    previous = element.getprevious()
    if _paragraph_page_numbering(previous) == (front_format, front_start) and _section_page_numbering(final_section) == (body_format, body_start):
        return {"status": "reused", "front_format": front_format, "body_format": body_format}, {"section_delta": 0, "paragraph_delta": 0}, [{"kind": "page_numbering", "status": "reused"}]
    front_section = deepcopy(final_section)
    _set_page_numbering(front_section, front_format, front_start)
    _set_page_numbering(final_section, body_format, body_start)
    marker = _section_break_paragraph(front_section)
    marker.set(qn("w:rsidR"), "F0F0F0F2")
    body.insert(body.index(element), marker)
    locator.register_generated(f"page-numbering:{operation.get('operation_id')}", marker)
    return {
        "status": "written",
        "front_format": front_format,
        "front_start": front_start,
        "body_format": body_format,
        "body_start": body_start,
    }, {"section_delta": 1, "paragraph_delta": 1}, [{"kind": "page_numbering", "status": "written"}]


def _set_page_numbering(section_properties: Any, number_format: str, start: int) -> None:
    node = next((child for child in section_properties if etree.QName(child).localname == "pgNumType"), None)
    if node is None:
        node = OxmlElement("w:pgNumType")
        section_properties.append(node)
    node.set(qn("w:fmt"), number_format)
    node.set(qn("w:start"), str(start))


def _section_page_numbering(section_properties: Any) -> tuple[str, int] | None:
    if section_properties is None:
        return None
    node = next((child for child in section_properties if etree.QName(child).localname == "pgNumType"), None)
    if node is None:
        return None
    return (_attr(node, "fmt") or "decimal", int(_attr(node, "start") or 1))


def _paragraph_page_numbering(element: Any) -> tuple[str, int] | None:
    if element is None or etree.QName(element).localname != "p":
        return None
    section = next((node for node in element.iter() if etree.QName(node).localname == "sectPr"), None)
    return _section_page_numbering(section)


def _set_orientation(section_properties: Any, orientation: str) -> None:
    page_size = next((child for child in section_properties if etree.QName(child).localname == "pgSz"), None)
    if page_size is None:
        page_size = OxmlElement("w:pgSz")
        section_properties.append(page_size)
    width = int(_attr(page_size, "w") or 11906)
    height = int(_attr(page_size, "h") or 16838)
    if orientation == "landscape":
        page_size.set(qn("w:w"), str(max(width, height)))
        page_size.set(qn("w:h"), str(min(width, height)))
        page_size.set(qn("w:orient"), "landscape")
    else:
        page_size.set(qn("w:w"), str(min(width, height)))
        page_size.set(qn("w:h"), str(max(width, height)))
        page_size.attrib.pop(qn("w:orient"), None)


def _paragraph_section_orientation(element: Any) -> str | None:
    if element is None or etree.QName(element).localname != "p":
        return None
    page_size = next((node for node in element.iter() if etree.QName(node).localname == "pgSz"), None)
    if page_size is None:
        return None
    return "landscape" if _attr(page_size, "orient") == "landscape" else "portrait"


def _attr(element: Any, name: str) -> str | None:
    for key, value in element.attrib.items():
        if etree.QName(key).localname == name:
            return str(value)
    return None
