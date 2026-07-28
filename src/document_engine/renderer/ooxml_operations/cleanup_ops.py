from __future__ import annotations

import hashlib
from typing import Any, Dict

from lxml import etree

from document_engine.renderer.source_locator import SourceLocator
from document_engine.utils.errors import SourceReferenceError

from .base import execute_safely, first_source_ref


class SafeEmptyParagraphOperationHandler:
    capabilities = frozenset({"micro_typography.safe_paragraph_delete"})
    composable = False

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            if not isinstance(locator_or_indexes, SourceLocator):
                raise ValueError("Safe paragraph deletion requires SourceLocator.")
            locator = locator_or_indexes
            paragraph = locator.resolve_paragraph_target(first_source_ref(operation))
            element = paragraph._p
            visible = "".join(node.text or "" for node in element.iter() if etree.QName(node).localname == "t")
            if visible.strip():
                raise SourceReferenceError("Safe-delete target is no longer empty.")
            prohibited = {
                "sectPr", "br", "lastRenderedPageBreak", "drawing", "pict", "object", "fldChar", "instrText",
                "bookmarkStart", "bookmarkEnd", "commentRangeStart", "commentRangeEnd", "commentReference",
                "footnoteReference", "endnoteReference", "sdt", "ins", "del", "moveFrom", "moveTo", "oMath", "oMathPara", "hyperlink",
            }
            present = {etree.QName(node).localname for node in element.iter()}
            if present & prohibited:
                raise SourceReferenceError("Safe-delete target acquired protected structure.", details={"structures": sorted(present & prohibited)})
            value = dict(operation.get("value") or {})
            expected_hash = str(value.get("xml_hash") or operation.get("preconditions", {}).get("xml_hash", ""))
            actual_hash = "sha256:" + hashlib.sha256(etree.tostring(element, with_tail=False).decode("utf-8", "replace").encode("utf-8")).hexdigest()
            if expected_hash and actual_hash != expected_hash:
                raise SourceReferenceError("Safe-delete XML hash precondition changed.")
            parent = element.getparent()
            if parent is None or etree.QName(parent).localname != "body":
                raise SourceReferenceError("Only proven-safe body paragraphs may be deleted.")
            parent.remove(element)
            locator.invalidate()
            return (
                {"status": "written", "finding_id": value.get("finding_id")},
                {"paragraph_delta": -1, "literal_text_changed": False},
                [{"kind": "empty_paragraph", "status": "deleted", "body_order": value.get("body_order")}],
            )

        return execute_safely(operation, run)


class ReviewMarkerOperationHandler:
    capabilities = frozenset({"micro_typography.review"})
    composable = True

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        return execute_safely(operation, lambda: ({"status": "review_only"}, {}, [{"kind": "review", "value": operation.get("value")}]))
