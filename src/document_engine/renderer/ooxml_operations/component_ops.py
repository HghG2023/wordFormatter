from __future__ import annotations

from copy import deepcopy
import hashlib
import re
from io import BytesIO
from pathlib import Path
from typing import Any, Dict

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from document_engine.renderer.source_locator import SourceLocator

from .base import execute_safely, first_source_ref


R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


class ComponentImportOperationHandler:
    capabilities = frozenset({"component.import"})
    composable = False

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            if not isinstance(locator_or_indexes, SourceLocator):
                raise ValueError("Component import requires SourceLocator")
            value = dict(operation.get("value") or {})
            source_path = Path(str(value.get("source_docx", ""))).resolve()
            if source_path.suffix.lower() != ".docx" or not source_path.is_file():
                raise ValueError("Component source must be an existing DOCX")
            component_key = str(value.get("component_id") or hashlib.sha256(
                f"{source_path}|{value.get('component_source_sha256', '')}|{value.get('position', 'document_start')}|{value.get('anchor', '')}".encode("utf-8")
            ).hexdigest()[:20])
            marker_name = f"wf_component_{re.sub(r'[^A-Za-z0-9_]', '_', component_key)}"[:40]
            if locator_or_indexes.resolve_bookmark(marker_name):
                return {"status": "reused", "component_id": component_key}, {
                    "paragraph_delta": 0, "table_delta": 0, "bookmark_delta": 0,
                    "section_delta": 0, "relationship_delta": 0, "field_delta": {},
                }, [{"kind": "component_import", "status": "reused", "component_id": component_key}]
            source = Document(str(source_path))
            target = locator_or_indexes.document
            clones = [deepcopy(child) for child in source._element.body if etree.QName(child).localname != "sectPr"]
            if not bool(value.get("allow_sections", False)):
                for clone in clones:
                    for section in [node for node in clone.iter() if etree.QName(node).localname == "sectPr"]:
                        parent = section.getparent()
                        if parent is not None:
                            parent.remove(section)
            _validate_styles_and_numbering(clones, target)
            relationship_delta, image_relationship_delta = _remap_relationships(clones, source, target)
            bookmark_delta = _remap_bookmarks(clones, target)
            _remap_drawing_ids(clones, target)
            body = target._element.body
            position = str(value.get("position", operation.get("anchor", "document_start")))
            if position == "document_start":
                index = 0
            else:
                anchor = locator_or_indexes.resolve(first_source_ref(operation), verify_fingerprint=False)
                element = getattr(anchor, "_element", None)
                if element is None:
                    element = getattr(anchor, "_p", None)
                if element is None:
                    element = getattr(anchor, "_tbl", None)
                if element is None:
                    element = anchor
                index = body.index(element) + (1 if position == "after" else 0)
            paragraph_delta = sum(1 for clone in clones if etree.QName(clone).localname == "p")
            table_delta = sum(1 for clone in clones if etree.QName(clone).localname == "tbl")
            section_delta = sum(
                1 for clone in clones for node in clone.iter()
                if etree.QName(node).localname == "sectPr"
            )
            field_delta = _field_counts(clones)
            marker_id = _next_bookmark_id(target, clones)
            marker_start = OxmlElement("w:bookmarkStart")
            marker_start.set(qn("w:id"), str(marker_id))
            marker_start.set(qn("w:name"), marker_name)
            marker_end = OxmlElement("w:bookmarkEnd")
            marker_end.set(qn("w:id"), str(marker_id))
            inserted = [marker_start, *clones, marker_end]
            for offset, clone in enumerate(inserted):
                body.insert(index + offset, clone)
            bookmark_delta += 1
            locator_or_indexes.register_generated(f"component:{operation.get('operation_id')}", tuple(inserted))
            actual = {
                "status": "written", "source_docx": str(source_path), "block_count": len(clones),
                "paragraph_delta": paragraph_delta, "table_delta": table_delta,
                "section_delta": section_delta,
                "bookmark_delta": bookmark_delta, "relationship_delta": relationship_delta,
                "component_id": component_key,
            }
            return actual, {
                "paragraph_delta": paragraph_delta, "table_delta": table_delta,
                "section_delta": section_delta,
                "bookmark_delta": bookmark_delta, "relationship_delta": relationship_delta,
                "field_delta": field_delta, "media_changed": image_relationship_delta > 0,
                "relationship_changed": relationship_delta > 0,
            }, [{"kind": "component_import", **actual}]

        return execute_safely(operation, run)


def _validate_styles_and_numbering(clones: list[Any], target: Any) -> None:
    available = {str(style.style_id) for style in target.styles}
    style_refs = {
        str(node.get(qn("w:val"), ""))
        for clone in clones
        for node in clone.iter()
        if etree.QName(node).localname in {"pStyle", "rStyle", "tblStyle"}
        and str(node.get(qn("w:val"), ""))
    }
    missing = sorted(style_refs - available)
    if missing:
        raise ValueError(f"Component styles are not available in the target template: {missing}")
    numbering = [
        str(node.get(qn("w:val"), ""))
        for clone in clones for node in clone.iter()
        if etree.QName(node).localname == "numId" and str(node.get(qn("w:val"), "")) not in {"", "0"}
    ]
    if numbering:
        raise ValueError("Component import does not accept private numbering definitions; use template-owned list styles")


def _remap_relationships(clones: list[Any], source: Any, target: Any) -> tuple[int, int]:
    mapping: dict[str, str] = {}
    before = _count_body_relationships(target.part.rels.values())
    for clone in clones:
        for node in clone.iter():
            for key, relationship_id in list(node.attrib.items()):
                if etree.QName(key).namespace != R_NS:
                    continue
                if relationship_id in mapping:
                    node.set(key, mapping[relationship_id])
                    continue
                relationship = source.part.rels.get(relationship_id)
                if relationship is None:
                    raise ValueError(f"Component relationship is missing: {relationship_id}")
                relation_type = str(relationship.reltype)
                if relation_type.endswith("/image"):
                    new_id, _ = target.part.get_or_add_image(BytesIO(relationship.target_part.blob))
                elif relation_type.endswith("/hyperlink") and relationship.is_external:
                    new_id = target.part.relate_to(relationship.target_ref, relation_type, is_external=True)
                else:
                    raise ValueError(f"Unsupported component relationship type: {relation_type}")
                mapping[relationship_id] = new_id
                node.set(key, new_id)
    after = _count_body_relationships(target.part.rels.values())
    return sum(after.values()) - sum(before.values()), after["image"] - before["image"]


def _count_body_relationships(values: Any) -> dict[str, int]:
    return {
        "image": sum(1 for rel in values if str(rel.reltype).endswith("/image")),
        "hyperlink": sum(1 for rel in values if str(rel.reltype).endswith("/hyperlink")),
    }


def _remap_bookmarks(clones: list[Any], target: Any) -> int:
    used_ids = {
        int(node.get(qn("w:id")))
        for node in target._element.iter()
        if etree.QName(node).localname == "bookmarkStart" and str(node.get(qn("w:id"), "")).isdigit()
    }
    used_names = {
        str(node.get(qn("w:name"), ""))
        for node in target._element.iter()
        if etree.QName(node).localname == "bookmarkStart"
    }
    id_mapping: dict[str, str] = {}
    added = 0
    next_id = max(used_ids, default=-1) + 1
    for clone in clones:
        for node in clone.iter():
            if etree.QName(node).localname != "bookmarkStart":
                continue
            old_id = str(node.get(qn("w:id"), ""))
            name = str(node.get(qn("w:name"), ""))
            if name in used_names:
                raise ValueError(f"Component bookmark collides with the target document: {name}")
            id_mapping[old_id] = str(next_id)
            node.set(qn("w:id"), str(next_id))
            used_names.add(name)
            next_id += 1
            added += 1
    for clone in clones:
        for node in clone.iter():
            if etree.QName(node).localname == "bookmarkEnd":
                old_id = str(node.get(qn("w:id"), ""))
                if old_id in id_mapping:
                    node.set(qn("w:id"), id_mapping[old_id])
    return added


def _remap_drawing_ids(clones: list[Any], target: Any) -> None:
    used = {
        int(node.get("id"))
        for node in target._element.iter()
        if etree.QName(node).localname == "docPr" and str(node.get("id", "")).isdigit()
    }
    next_id = max(used, default=0) + 1
    for clone in clones:
        for node in clone.iter():
            if etree.QName(node).localname == "docPr":
                node.set("id", str(next_id))
                next_id += 1


def _field_counts(clones: list[Any]) -> dict[str, int]:
    result: dict[str, int] = {}
    for clone in clones:
        for node in clone.iter():
            local = etree.QName(node).localname
            if local == "instrText":
                instruction = node.text or ""
            elif local == "fldSimple":
                instruction = str(node.get(qn("w:instr"), ""))
            else:
                continue
            field_type = " ".join(instruction.split()).split(" ", 1)[0].upper()
            if field_type:
                result[field_type] = result.get(field_type, 0) + 1
    return result


def _next_bookmark_id(target: Any, clones: list[Any]) -> int:
    values = [target._element, *clones]
    used = {
        int(node.get(qn("w:id")))
        for root in values for node in root.iter()
        if etree.QName(node).localname == "bookmarkStart" and str(node.get(qn("w:id"), "")).isdigit()
    }
    value = 0
    while value in used:
        value += 1
    return value
