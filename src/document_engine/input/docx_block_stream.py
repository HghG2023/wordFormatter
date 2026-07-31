from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from docx import Document
from docx.document import Document as DocumentObject
from docx.table import Table
from docx.text.paragraph import Paragraph
from lxml import etree

from document_engine.contracts.source_reference import SourceReference


R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


@dataclass(frozen=True)
class DocxBlock:
    """A body-level DOCX object in exact document.xml order."""

    kind: str
    source_ref: SourceReference
    element: Any
    paragraph: Paragraph | None = None
    table: Table | None = None
    has_page_break: bool = False
    has_section_break: bool = False


def iter_docx_blocks(path_or_document: str | Path | DocumentObject) -> Iterator[DocxBlock]:
    """Yield paragraphs, tables, figures, and passthrough objects in OOXML body order."""

    document = path_or_document if isinstance(path_or_document, DocumentObject) else Document(str(path_or_document))
    body = document._element.body
    paragraph_index = 0
    table_index = 0
    semantic_order = 0
    tag_counts: dict[str, int] = {}
    for body_order, child in enumerate(body.iterchildren()):
        local = etree.QName(child).localname
        if local in {"bookmarkStart", "bookmarkEnd"}:
            continue
        if local == "p" and _attribute_local(child, "rsidR") in {"F0F0F0F0", "F0F0F0F1", "F0F0F0F2"}:
            continue
        tag_counts[local] = tag_counts.get(local, 0) + 1
        xml_path = f"/w:document/w:body/w:{local}[{tag_counts[local]}]"
        relationship_ids = tuple(_relationship_ids(child))
        paragraph = None
        table = None
        infrastructure = False
        source_id = f"src_{semantic_order + 1:06d}"
        if local == "p":
            paragraph = Paragraph(child, document._body)
            kind = "figure_container" if _has_local(child, "blip") else "paragraph"
            ref = _reference(body_order, kind, local, xml_path, paragraph_index, None, relationship_ids, child, source_id=source_id)
            paragraph_index += 1
        elif local == "tbl":
            table = Table(child, document._body)
            kind = "table"
            ref = _reference(body_order, kind, local, xml_path, None, table_index, relationship_ids, child, source_id=source_id)
            table_index += 1
        elif local == "sectPr":
            kind = "section_break"
            ref = _reference(body_order, kind, local, xml_path, None, None, relationship_ids, child, source_id=source_id)
        else:
            kind = "unknown"
            ref = _reference(body_order, kind, local, xml_path, None, None, relationship_ids, child, source_id=source_id)
        yield DocxBlock(
            kind=kind,
            source_ref=ref,
            element=child,
            paragraph=paragraph,
            table=table,
            has_page_break=_has_page_break(child),
            has_section_break=_has_local(child, "sectPr"),
        )
        if not infrastructure:
            semantic_order += 1


def _reference(
    body_order: int,
    kind: str,
    local: str,
    xml_path: str,
    paragraph_index: int | None,
    table_index: int | None,
    relationship_ids: tuple[str, ...],
    element: Any,
    source_id: str | None = None,
) -> SourceReference:
    fingerprint = hashlib.sha256(etree.tostring(element, with_tail=False)).hexdigest()
    return SourceReference(
        source_id=source_id or f"src_{body_order + 1:06d}",
        part_name="word/document.xml",
        body_order=body_order,
        object_kind=kind,
        xml_tag=f"w:{local}",
        xml_path=xml_path,
        paragraph_index=paragraph_index,
        table_index=table_index,
        relationship_ids=relationship_ids,
        fingerprint=f"sha256:{fingerprint}",
    )


def _relationship_ids(element: Any) -> list[str]:
    values: list[str] = []
    for descendant in element.iter():
        for attribute, value in descendant.attrib.items():
            if attribute.startswith(f"{{{R_NS}}}") and value not in values:
                values.append(str(value))
    return values


def _has_local(element: Any, local_name: str) -> bool:
    return any(etree.QName(descendant).localname == local_name for descendant in element.iter())


def _has_page_break(element: Any) -> bool:
    for descendant in element.iter():
        if etree.QName(descendant).localname != "br":
            continue
        if any(etree.QName(key).localname == "type" and value == "page" for key, value in descendant.attrib.items()):
            return True
    return False


def _visible_text(element: Any) -> str:
    return "".join(descendant.text or "" for descendant in element.iter() if etree.QName(descendant).localname == "t")


def _attribute_local(element: Any, name: str) -> str | None:
    for key, value in element.attrib.items():
        if etree.QName(key).localname == name:
            return str(value)
    return None
