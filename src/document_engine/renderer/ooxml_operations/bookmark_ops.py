from __future__ import annotations

from typing import Any, Dict

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from document_engine.renderer.source_locator import SourceLocator
from document_engine.utils.errors import SourceReferenceError

from .base import execute_safely, first_source_ref


class BookmarkOperationHandler:
    capabilities = frozenset({"bookmark.write", "object.identity"})
    composable = True

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            if not isinstance(locator_or_indexes, SourceLocator):
                raise ValueError("Bookmark operations require SourceLocator")
            locator = locator_or_indexes
            value = dict(operation.get("value") or {})
            name = str(value.get("name", ""))
            if not name or not name[0].isalpha() or any(character not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_" for character in name):
                raise ValueError(f"Unsafe bookmark name: {name!r}")
            existing = locator.resolve_bookmark(name)
            if existing:
                return {"status": "reused", "name": name}, {"bookmark_delta": 0}, [{"kind": "bookmark", "name": name, "status": "reused"}]
            target = locator.resolve(first_source_ref(operation), verify_fingerprint=False)
            element = getattr(target, "_element", None)
            if element is None:
                element = getattr(target, "_p", None)
            if element is None:
                element = getattr(target, "_tbl", None)
            if element is None:
                element = target
            if element is None:
                raise SourceReferenceError("Bookmark target has no OOXML element.")
            bookmark_id = _bookmark_id(locator, value.get("bookmark_id"))
            start = OxmlElement("w:bookmarkStart")
            start.set(qn("w:id"), str(bookmark_id))
            start.set(qn("w:name"), name)
            end = OxmlElement("w:bookmarkEnd")
            end.set(qn("w:id"), str(bookmark_id))
            local = etree.QName(element).localname
            if local == "p":
                insertion_index = 1 if len(element) and etree.QName(element[0]).localname == "pPr" else 0
                element.insert(insertion_index, start)
                element.append(end)
            elif local == "tbl":
                parent = element.getparent()
                if parent is None:
                    raise SourceReferenceError("Table bookmark target is detached.")
                index = parent.index(element)
                parent.insert(index, start)
                parent.insert(index + 2, end)
            else:
                parent = element.getparent()
                if parent is None:
                    raise SourceReferenceError("Bookmark target is detached.")
                index = parent.index(element)
                parent.insert(index, start)
                parent.insert(index + 2, end)
            locator.register_generated(str(operation.get("metadata", {}).get("target_object_id", name)), (start, end))
            return {"status": "written", "name": name, "bookmark_id": bookmark_id}, {"bookmark_delta": 1}, [{"kind": "bookmark", "name": name, "bookmark_id": bookmark_id, "status": "written"}]

        return execute_safely(operation, run)


def _bookmark_id(locator: SourceLocator, requested: Any) -> int:
    used = {
        int(value)
        for element in locator.document._element.iter()
        if etree.QName(element).localname == "bookmarkStart"
        for key, value in element.attrib.items()
        if etree.QName(key).localname == "id" and str(value).isdigit()
    }
    if requested is not None and str(requested).isdigit() and int(requested) not in used:
        return int(requested)
    value = 0
    while value in used:
        value += 1
    return value
