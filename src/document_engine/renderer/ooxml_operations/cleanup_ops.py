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
            value = dict(operation.get("value") or {})
            address = value.get("table_address") or operation.get("preconditions", {}).get("table_address")
            table_address = {str(key): int(item) for key, item in address.items()} if isinstance(address, dict) else None
            paragraph = locator.resolve_paragraph_target(first_source_ref(operation), table_address)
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
            expected_hash = str(value.get("xml_hash") or operation.get("preconditions", {}).get("xml_hash", ""))
            actual_hash = "sha256:" + hashlib.sha256(etree.tostring(element, with_tail=False).decode("utf-8", "replace").encode("utf-8")).hexdigest()
            if expected_hash and actual_hash != expected_hash and not table_address:
                raise SourceReferenceError("Safe-delete XML hash precondition changed.")
            parent = element.getparent()
            parent_kind = etree.QName(parent).localname if parent is not None else ""
            if parent_kind == "tc":
                paragraph_count = sum(1 for child in parent if etree.QName(child).localname == "p")
                if not table_address or paragraph_count <= 1:
                    raise SourceReferenceError("A table cell must retain at least one paragraph.")
            elif parent_kind != "body":
                raise SourceReferenceError("Only proven-safe body or redundant table-cell paragraphs may be deleted.")
            parent.remove(element)
            locator.invalidate()
            return (
                {"status": "written", "finding_id": value.get("finding_id")},
                {"paragraph_delta": -1, "literal_text_changed": False},
                [{
                    "kind": "table_cell_empty_paragraph" if parent_kind == "tc" else "empty_paragraph",
                    "status": "deleted", "body_order": value.get("body_order"),
                    "table_address": table_address,
                }],
            )

        return execute_safely(operation, run)


class ReviewMarkerOperationHandler:
    capabilities = frozenset({"micro_typography.review"})
    composable = True

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        return execute_safely(operation, lambda: ({"status": "review_only"}, {}, [{"kind": "review", "value": operation.get("value")}]))
