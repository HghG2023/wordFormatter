from __future__ import annotations

from typing import Any, Dict

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from document_engine.renderer.source_locator import SourceLocator
from document_engine.utils.errors import SourceReferenceError

from .base import execute_safely


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = f"{{{W_NS}}}"


class NoteOperationHandler:
    capabilities = frozenset({"notes.preserve", "notes.style"})
    composable = True

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            if not isinstance(locator_or_indexes, SourceLocator):
                raise ValueError("Note operations require SourceLocator")
            value = dict(operation.get("value") or {})
            part_name = str(value.get("part_name", ""))
            if part_name not in {"word/footnotes.xml", "word/endnotes.xml"}:
                raise ValueError(f"Unsupported note part: {part_name!r}")
            binding = dict(value.get("style_binding") or {})
            style_id = str(binding.get("style_id", ""))
            if not style_id:
                raise ValueError("Note styling requires an exact style binding")
            part = next(
                (
                    item
                    for item in locator_or_indexes.document.part.package.parts
                    if str(item.partname).lstrip("/") == part_name
                ),
                None,
            )
            if part is None:
                raise SourceReferenceError("The planned note part is not present in the package.", details={"part_name": part_name})
            root = etree.fromstring(part.blob, parser=etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False))
            changed = 0
            note_tag = "footnote" if part_name.endswith("footnotes.xml") else "endnote"
            for note in root.findall(f"{W}{note_tag}"):
                note_id = _attr(note, "id") or ""
                if note_id.startswith("-") or note_id == "0":
                    continue
                for paragraph in note.findall(f".//{W}p"):
                    ppr = next((child for child in paragraph if etree.QName(child).localname == "pPr"), None)
                    if ppr is None:
                        ppr = OxmlElement("w:pPr")
                        paragraph.insert(0, ppr)
                    style = next((child for child in ppr if etree.QName(child).localname == "pStyle"), None)
                    if style is None:
                        style = OxmlElement("w:pStyle")
                        ppr.insert(0, style)
                    if _attr(style, "val") != style_id:
                        style.set(qn("w:val"), style_id)
                        changed += 1
            payload = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            if hasattr(part, "_element"):
                part._element = root
            part._blob = payload
            status = "written" if changed else "reused"
            return {"status": status, "part_name": part_name, "style_id": style_id, "paragraphs_changed": changed}, {"style_changed": bool(changed)}, [{"kind": "notes", "status": status, "part_name": part_name, "paragraphs_changed": changed}]

        return execute_safely(operation, run)


def _attr(element: Any, name: str) -> str | None:
    for key, value in element.attrib.items():
        if etree.QName(key).localname == name:
            return str(value)
    return None
