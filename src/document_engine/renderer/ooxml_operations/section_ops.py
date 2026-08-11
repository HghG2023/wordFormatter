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
    capabilities = frozenset({"section.create", "section.restore", "page.numbering", "page.setup"})
    composable = False

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            if not isinstance(locator_or_indexes, SourceLocator):
                raise ValueError("Section operations require SourceLocator")
            locator = locator_or_indexes
            name = operation.get("operation")
            if name == "section.apply_page_setup":
                return _apply_page_setup(operation, locator)
            if name == "section.insert_break":
                return _insert_explicit_break(operation, locator)
            if name == "section.configure_page_numbering":
                return _configure_page_numbering(operation, locator)
            if name == "section.configure_regions":
                return _configure_regions(operation, locator)
            table = locator.resolve(first_source_ref(operation), expected_kind="table", verify_fingerprint=False)
            element = table._tbl
            previous, following = element.getprevious(), element.getnext()
            if _paragraph_section_orientation(previous) == "portrait" and _paragraph_section_orientation(following) == "landscape":
                return {"status": "reused"}, {"section_delta": 0, "paragraph_delta": 0}, [{"kind": "section", "status": "reused"}]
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
            return {"status": "written", "restore_orientation": "portrait"}, {"section_delta": 2, "paragraph_delta": 2}, [{"kind": "section", "status": "written", "orientation": "landscape"}]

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
    _set_break_type(front_section, str(value.get("break_type", "next_page")))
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


def _configure_regions(operation: Dict[str, Any], locator: SourceLocator):
    boundary = locator.resolve(first_source_ref(operation), expected_kind="paragraph", verify_fingerprint=False)
    body_start = boundary._p
    body = body_start.getparent()
    value = dict(operation.get("value") or {})
    component_id = str(value.get("cover_component_id", ""))
    marker_name = f"wf_component_{''.join(character if character.isalnum() or character == '_' else '_' for character in component_id)}"[:40]
    bookmark_start = next(
        (node for node in body.iter() if etree.QName(node).localname == "bookmarkStart" and node.get(qn("w:name")) == marker_name),
        None,
    )
    if bookmark_start is None:
        raise SourceReferenceError("The configured cover component bookmark is missing", details={"component_id": component_id})
    bookmark_id = str(bookmark_start.get(qn("w:id"), ""))
    bookmark_end = next(
        (node for node in body.iter() if etree.QName(node).localname == "bookmarkEnd" and str(node.get(qn("w:id"), "")) == bookmark_id),
        None,
    )
    if bookmark_end is None or bookmark_end.getparent() is not body:
        raise SourceReferenceError("The cover component boundary is not a deterministic body-level range")
    final_section = next((child for child in reversed(list(body)) if etree.QName(child).localname == "sectPr"), None)
    if final_section is None:
        raise SourceReferenceError("Document has no final section properties")
    before_body = body_start.getprevious()
    cover_boundary = bookmark_end.getprevious()
    if (
        _paragraph_has_section(cover_boundary)
        and _paragraph_has_section(before_body)
        and _paragraph_page_numbering(before_body) == _numbering_tuple(value.get("front_matter", {}), "lowerRoman", 1)
        and _section_page_numbering(final_section) == _numbering_tuple(value.get("body", {}), "decimal", 1)
    ):
        return {
            "status": "reused", "roles": ["cover", "front_matter", "body"],
        }, {"section_delta": 0, "paragraph_delta": 0, "layout_changed": False}, [{"kind": "page_regions", "status": "reused"}]

    front = dict(value.get("front_matter") or {})
    body_policy = dict(value.get("body") or {})
    cover_section = deepcopy(final_section)
    front_section = deepcopy(final_section)
    _remove_page_numbering(cover_section)
    _set_page_numbering(front_section, str(front.get("format", "lowerRoman")), max(1, int(front.get("start", 1))))
    _set_page_numbering(final_section, str(body_policy.get("format", "decimal")), max(1, int(body_policy.get("start", 1))))
    _set_break_type(cover_section, "next_page")
    _set_break_type(front_section, str(value.get("break_type", "next_page")))
    _attach_section_properties(cover_boundary, cover_section, boundary_role="cover")
    _attach_section_properties(before_body, front_section, boundary_role="front_matter")
    locator.register_generated(
        f"page-regions:{operation.get('operation_id')}",
        (cover_section, front_section),
    )
    sections = _section_role_inventory(locator)
    return {
        "status": "written", "roles": ["cover", "front_matter", "body"],
        "sections": sections,
    }, {"section_delta": 2, "paragraph_delta": 0, "layout_changed": True}, [{"kind": "page_regions", "status": "written", "sections": sections}]


def _numbering_tuple(value: Any, default_format: str, default_start: int) -> tuple[str, int]:
    item = dict(value or {})
    return str(item.get("format", default_format)), max(1, int(item.get("start", default_start)))


def _paragraph_has_section(element: Any) -> bool:
    return (
        element is not None
        and etree.QName(element).localname == "p"
        and any(etree.QName(node).localname == "sectPr" for node in element.iter())
    )


def _attach_section_properties(paragraph: Any, section_properties: Any, *, boundary_role: str) -> None:
    if paragraph is None or etree.QName(paragraph).localname != "p":
        raise SourceReferenceError(
            "A deterministic section boundary must attach to a body-level paragraph",
            details={"section_role": boundary_role},
        )
    ppr = next((child for child in paragraph if etree.QName(child).localname == "pPr"), None)
    if ppr is None:
        ppr = OxmlElement("w:pPr")
        paragraph.insert(0, ppr)
    existing = next((child for child in ppr if etree.QName(child).localname == "sectPr"), None)
    if existing is not None:
        raise SourceReferenceError(
            "The deterministic section boundary already owns section properties",
            details={"section_role": boundary_role},
        )
    ppr.append(section_properties)


def _remove_page_numbering(section_properties: Any) -> None:
    for child in list(section_properties):
        if etree.QName(child).localname == "pgNumType":
            section_properties.remove(child)


def _section_role_inventory(locator: SourceLocator) -> list[Dict[str, Any]]:
    output = []
    sections = [node for node in locator.document._element.iter() if etree.QName(node).localname == "sectPr"]
    for index, section in enumerate(sections):
        numbering = _section_page_numbering(section)
        output.append({
            "index": index,
            "role": "cover" if index == 0 else ("front_matter" if index == 1 else "body"),
            "page_number_format": numbering[0] if numbering else None,
            "page_number_start": numbering[1] if numbering else None,
            "different_first_page": any(etree.QName(child).localname == "titlePg" for child in section),
            "break_type": next((_attr(child, "val") or "nextPage" for child in section if etree.QName(child).localname == "type"), "nextPage"),
        })
    return output


def _apply_page_setup(operation: Dict[str, Any], locator: SourceLocator):
    value = dict(operation.get("value") or {})
    sections = [node for node in locator.document._element.iter() if etree.QName(node).localname == "sectPr"]
    if str(value.get("apply_to", "all")) == "final":
        sections = sections[-1:]
    changed = 0
    for section in sections:
        page_size = next((child for child in section if etree.QName(child).localname == "pgSz"), None)
        if page_size is None:
            page_size = OxmlElement("w:pgSz")
            section.append(page_size)
        width = int(value.get("width_twips", 11906))
        height = int(value.get("height_twips", 16838))
        orientation = str(value.get("orientation", "portrait"))
        if orientation == "landscape":
            width, height = max(width, height), min(width, height)
        else:
            width, height = min(width, height), max(width, height)
        changed += _set_attr(page_size, "w", width)
        changed += _set_attr(page_size, "h", height)
        changed += _set_attr(page_size, "orient", "landscape" if orientation == "landscape" else None)
        margins = next((child for child in section if etree.QName(child).localname == "pgMar"), None)
        if margins is None:
            margins = OxmlElement("w:pgMar")
            section.append(margins)
        for source, target in (
            ("margin_top_twips", "top"), ("margin_bottom_twips", "bottom"),
            ("margin_left_twips", "left"), ("margin_right_twips", "right"),
            ("header_distance_twips", "header"), ("footer_distance_twips", "footer"),
            ("gutter_twips", "gutter"),
        ):
            changed += _set_attr(margins, target, max(0, int(value.get(source, 0))))
        columns = next((child for child in section if etree.QName(child).localname == "cols"), None)
        if columns is None:
            columns = OxmlElement("w:cols")
            section.append(columns)
        changed += _set_attr(columns, "num", max(1, int(value.get("columns", 1))))
    status = "written" if changed else "reused"
    return {"status": status, "sections_updated": len(sections), "changed_property_count": changed}, {"section_delta": 0, "layout_changed": bool(changed)}, [{"kind": "page_setup", "status": status, "sections_updated": len(sections)}]


def _insert_explicit_break(operation: Dict[str, Any], locator: SourceLocator):
    anchor = locator.resolve(first_source_ref(operation), expected_kind="paragraph", verify_fingerprint=False)
    value = dict(operation.get("value") or {})
    position = str(value.get("position", "before"))
    if position not in {"before", "after"}:
        raise ValueError("section break position must be before|after")
    adjacent = anchor._p.getprevious() if position == "before" else anchor._p.getnext()
    if adjacent is not None and etree.QName(adjacent).localname == "p" and adjacent.get(qn("w:rsidR")) == "F0F0F0F3":
        return {"status": "reused", "position": position}, {"section_delta": 0, "paragraph_delta": 0}, [{"kind": "section_break", "status": "reused"}]
    final_section = next((child for child in reversed(list(anchor._p.getparent())) if etree.QName(child).localname == "sectPr"), None)
    if final_section is None:
        raise SourceReferenceError("Document has no final section properties")
    section = deepcopy(final_section)
    _set_break_type(section, str(value.get("type", "next_page")))
    page_number = dict(value.get("page_number") or {})
    if page_number:
        _set_page_numbering(section, str(page_number.get("format", "decimal")), max(1, int(page_number.get("start", 1))))
    marker = _section_break_paragraph(section)
    marker.set(qn("w:rsidR"), "F0F0F0F3")
    body = anchor._p.getparent()
    index = body.index(anchor._p) + (1 if position == "after" else 0)
    body.insert(index, marker)
    locator.register_generated(f"section-break:{operation.get('operation_id')}", marker)
    return {"status": "written", "position": position, "type": value.get("type", "next_page")}, {"section_delta": 1, "paragraph_delta": 1}, [{"kind": "section_break", "status": "written", "position": position}]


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


def _set_break_type(section_properties: Any, value: str) -> None:
    normalized = {
        "next_page": "nextPage", "continuous": "continuous", "odd_page": "oddPage", "even_page": "evenPage",
        "nextPage": "nextPage", "oddPage": "oddPage", "evenPage": "evenPage",
    }.get(value)
    if normalized is None:
        raise ValueError(f"Unsupported section break type: {value}")
    node = next((child for child in section_properties if etree.QName(child).localname == "type"), None)
    if node is None:
        node = OxmlElement("w:type")
        section_properties.insert(0, node)
    node.set(qn("w:val"), normalized)


def _set_attr(element: Any, name: str, value: Any) -> int:
    key = qn(f"w:{name}")
    if value is None:
        if key in element.attrib:
            del element.attrib[key]
            return 1
        return 0
    requested = str(value)
    if element.get(key) == requested:
        return 0
    element.set(key, requested)
    return 1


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
