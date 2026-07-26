from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Any, Dict

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from lxml import etree

from document_engine.contracts.source_reference import source_id_of
from document_engine.utils.errors import SourceReferenceError

from .source_locator import SourceLocator


@dataclass
class OperationResult:
    """Auditable result for one RenderOperation."""

    operation_id: str
    node_id: str | None
    source_id: str
    operation: str
    requested_value: Any
    actual_value: Any
    status: str
    message: str = ""
    duration_ms: float = 0.0
    error_code: str | None = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def execute_operation(operation: Dict[str, Any], locator_or_indexes: SourceLocator | Dict[str, Any]) -> OperationResult:
    """Execute one operation exactly; failures never become silent success."""

    started = time.perf_counter()
    op = str(operation.get("operation", ""))
    source_refs = list(operation.get("source_refs", []))
    source_id = str(operation.get("source_id") or (source_id_of(source_refs[0]) if source_refs else ""))
    result = OperationResult(
        operation_id=str(operation.get("operation_id", "")),
        node_id=operation.get("node_id"),
        source_id=source_id,
        operation=op,
        requested_value=operation.get("value"),
        actual_value=None,
        status="failed",
    )
    try:
        target = _resolve(source_refs, locator_or_indexes, operation.get("preconditions", {}))
        if target is None:
            raise SourceReferenceError("Operation has no resolvable source target.", details={"source_id": source_id})
        if op == "preserve_object":
            result.actual_value = "preserved"
        elif op == "set_text":
            if not operation.get("metadata", {}).get("allow_text_rewrite"):
                result.status = "blocked"
                result.message = "Text rewrite was not explicitly enabled."
                result.error_code = "RENDER_OPERATION_FAILED"
                return _finish(result, started)
            target.text = str(operation.get("value", ""))
            result.actual_value = target.text
        elif op in {"apply_paragraph_style", "apply_table_style"}:
            result.actual_value = _apply_exact_style(target, operation.get("value"))
        elif op == "clear_direct_formatting":
            result.actual_value = _clear_direct_formatting(target, str(operation.get("value", "safe")))
        elif op == "set_keep_with_next":
            target.paragraph_format.keep_with_next = bool(operation.get("value", True))
            result.actual_value = target.paragraph_format.keep_with_next
        elif op == "set_keep_together":
            requested = bool(operation.get("value", True))
            paragraph_format = getattr(target, "paragraph_format", None)
            if paragraph_format is not None:
                paragraph_format.keep_together = requested
                result.actual_value = paragraph_format.keep_together
            elif hasattr(target, "rows"):
                # Word does not expose a whole-table keep-together switch. The
                # closest lossless behavior is preventing every row from
                # splitting across pages; no table content or structure changes.
                for row in target.rows:
                    tr_pr = row._tr.get_or_add_trPr()
                    existing = [child for child in tr_pr if etree.QName(child).localname == "cantSplit"]
                    for child in existing:
                        tr_pr.remove(child)
                    if requested:
                        tr_pr.append(OxmlElement("w:cantSplit"))
                result.actual_value = {"rows_prevented_from_splitting": len(target.rows), "enabled": requested}
            else:
                raise ValueError("set_keep_together requires a paragraph or table target")
        elif op == "set_page_break_before":
            target.paragraph_format.page_break_before = bool(operation.get("value", True))
            result.actual_value = target.paragraph_format.page_break_before
        elif op == "set_alignment":
            value = str(operation.get("value", "")).lower()
            alignment = {"center": WD_ALIGN_PARAGRAPH.CENTER, "left": WD_ALIGN_PARAGRAPH.LEFT, "right": WD_ALIGN_PARAGRAPH.RIGHT, "justify": WD_ALIGN_PARAGRAPH.JUSTIFY}.get(value)
            if alignment is None:
                raise ValueError(f"Unsupported alignment: {value}")
            target.alignment = alignment
            result.actual_value = value
        else:
            result.status = "unsupported"
            result.message = f"Unsupported operation: {op}"
            result.error_code = "RENDER_OPERATION_FAILED"
            return _finish(result, started)
        result.status = "success"
        return _finish(result, started)
    except SourceReferenceError as exc:
        result.status = "failed" if operation.get("critical", True) else "review_required"
        result.message = exc.message
        result.error_code = exc.code
        return _finish(result, started)
    except Exception as exc:
        result.status = "failed" if operation.get("critical", True) else "review_required"
        result.message = str(exc)
        result.error_code = "RENDER_OPERATION_FAILED"
        return _finish(result, started)


def _resolve(source_refs: list[Any], locator_or_indexes: SourceLocator | Dict[str, Any], preconditions: Dict[str, Any]) -> Any:
    if isinstance(locator_or_indexes, SourceLocator):
        last_error: SourceReferenceError | None = None
        for ref in source_refs:
            try:
                return locator_or_indexes.resolve(ref, verify_fingerprint=True)
            except SourceReferenceError as exc:
                last_error = exc
        if last_error:
            raise last_error
        return None
    for ref in source_refs:
        key = str(ref)
        if key in locator_or_indexes:
            return locator_or_indexes[key]
    return None


def _apply_exact_style(target: Any, value: Any) -> Dict[str, str]:
    if not isinstance(value, dict) or not value.get("style_id") or not value.get("style_name"):
        raise ValueError("Operation does not contain an exact StyleBinding.")
    style_id = str(value["style_id"])
    style_name = str(value["style_name"])
    part = getattr(target, "part", None)
    if part is None:
        parent = getattr(target, "_parent", None)
        part = getattr(parent, "part", None)
    document = getattr(part, "document", None)
    styles = getattr(document, "styles", None)
    if styles is None:
        raise ValueError("Cannot resolve styles for target object.")
    matches = [style for style in styles if getattr(style, "style_id", None) == style_id]
    if len(matches) != 1:
        raise ValueError(f"Bound style_id is not uniquely present: {style_id}")
    if getattr(matches[0], "name", None) != style_name:
        raise ValueError(f"Bound style name does not match style_id: {style_id}")
    target.style = matches[0]
    actual = getattr(target.style, "style_id", "")
    if actual != style_id:
        raise ValueError(f"Style assignment verification failed: {style_id} != {actual}")
    return {"style_id": actual, "style_name": getattr(target.style, "name", style_name)}


def _clear_direct_formatting(target: Any, policy: str) -> str:
    if policy == "none":
        return "none"
    paragraph_element = getattr(target, "_p", None)
    if paragraph_element is None:
        return "not_applicable"
    # Safe mode removes only paragraph-mark run properties. It never touches
    # content runs, hyperlinks, fields, formulas, drawings, or revision markup.
    ppr = next((child for child in paragraph_element if etree.QName(child).localname == "pPr"), None)
    if ppr is not None:
        for child in list(ppr):
            if etree.QName(child).localname == "rPr":
                ppr.remove(child)
    if policy == "aggressive":
        removable = {"rFonts", "b", "bCs", "i", "iCs", "u", "color", "sz", "szCs", "highlight", "shd"}
        for run in getattr(target, "runs", []):
            rpr = getattr(run._r, "rPr", None)
            if rpr is None:
                continue
            for child in list(rpr):
                if etree.QName(child).localname in removable:
                    rpr.remove(child)
    return policy


def _finish(result: OperationResult, started: float) -> OperationResult:
    result.duration_ms = round((time.perf_counter() - started) * 1000, 3)
    return result
