from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Any, Dict, List

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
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
    expected_effects: Dict[str, Any] | None = None
    actual_effects: Dict[str, Any] | None = None
    idempotency_key: str = ""
    origin_intent_id: str = ""
    evidence: List[Dict[str, Any]] | None = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def execute_operation(operation: Dict[str, Any], locator_or_indexes: SourceLocator | Dict[str, Any]) -> OperationResult:
    """Dispatch one operation through the registered handler contract."""

    from .operation_registry import default_operation_registry

    return default_operation_registry().execute(operation, locator_or_indexes)


def _execute_legacy_operation(operation: Dict[str, Any], locator_or_indexes: SourceLocator | Dict[str, Any]) -> OperationResult:
    """Execute a historical style/layout operation behind a registry adapter."""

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
        expected_effects=dict(operation.get("expected_effects", {})),
        idempotency_key=str(operation.get("idempotency_key", "")),
        origin_intent_id=str(operation.get("origin_intent_id", "")),
        evidence=[],
    )
    try:
        target = _resolve(
            source_refs,
            locator_or_indexes,
            operation.get("preconditions", {}),
            verify_fingerprint=op != "preserve_object",
        )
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
            result.actual_value = _clear_direct_formatting(
                target,
                str(operation.get("value", "safe")),
                semantic_role=str(operation.get("metadata", {}).get("semantic_role", "")),
            )
        elif op == "suppress_style_numbering":
            result.actual_value = _suppress_style_numbering(target)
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
        elif op == "resize_images":
            result.actual_value = _resize_images(target, operation.get("value"))
        elif op == "repeat_table_header":
            result.actual_value = _repeat_table_header(target, bool(operation.get("value", True)))
        else:
            result.status = "unsupported"
            result.message = f"Unsupported operation: {op}"
            result.error_code = "RENDER_OPERATION_FAILED"
            return _finish(result, started)
        result.status = "success"
        result.actual_effects = _legacy_actual_effects(op, result.actual_value)
        result.evidence = [{"kind": "operation_result", "actual_value": result.actual_value}]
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


def _resolve(
    source_refs: list[Any],
    locator_or_indexes: SourceLocator | Dict[str, Any],
    preconditions: Dict[str, Any],
    *,
    verify_fingerprint: bool = True,
) -> Any:
    if isinstance(locator_or_indexes, SourceLocator):
        last_error: SourceReferenceError | None = None
        for ref in source_refs:
            try:
                return locator_or_indexes.resolve(ref, verify_fingerprint=verify_fingerprint)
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


def _clear_direct_formatting(target: Any, policy: str, *, semantic_role: str = "") -> Dict[str, Any] | str:
    if policy == "none":
        return "none"
    paragraph_element = getattr(target, "_p", None)
    if paragraph_element is None:
        return "not_applicable"
    # Applying a paragraph style does not remove direct formatting. Normalize
    # the style-owned paragraph properties so the selected template style and
    # its docDefaults can actually control layout.
    removable_paragraph_properties = {
        "adjustRightInd",
        "autoSpaceDE",
        "autoSpaceDN",
        "bidi",
        "cnfStyle",
        "contextualSpacing",
        "divId",
        "framePr",
        "ind",
        "jc",
        "keepLines",
        "keepNext",
        "kinsoku",
        "mirrorIndents",
        "outlineLvl",
        "overflowPunct",
        "pageBreakBefore",
        "pBdr",
        "rPr",
        "shd",
        "snapToGrid",
        "spacing",
        "suppressAutoHyphens",
        "suppressLineNumbers",
        "tabs",
        "textAlignment",
        "textDirection",
        "textboxTightWrap",
        "topLinePunct",
        "widowControl",
        "wordWrap",
    }
    ppr = next((child for child in paragraph_element if etree.QName(child).localname == "pPr"), None)
    paragraph_properties_removed = 0
    if ppr is not None:
        for child in list(ppr):
            if etree.QName(child).localname in removable_paragraph_properties:
                ppr.remove(child)
                paragraph_properties_removed += 1

    # Safe mode removes font metrics and decorative overrides that compete
    # with the template while preserving intentional inline emphasis in body
    # text. Headings, titles, and captions are entirely role-owned, so their
    # direct bold/italic/underline also has to yield to the template style.
    removable_run_properties = {
        "bdr",
        "caps",
        "color",
        "dstrike",
        "eastAsianLayout",
        "effect",
        "emboss",
        "em",
        "fitText",
        "highlight",
        "imprint",
        "kern",
        "lang",
        "outline",
        "position",
        "rFonts",
        "shadow",
        "shd",
        "smallCaps",
        "spacing",
        "strike",
        "sz",
        "szCs",
        "w",
    }
    role_owns_emphasis = semantic_role in {"document.title", "document_title"} or semantic_role.startswith("heading.") or semantic_role.startswith("caption.")
    if policy == "aggressive" or role_owns_emphasis:
        removable_run_properties.update({"b", "bCs", "i", "iCs", "u", "vertAlign"})

    run_properties_removed = 0
    runs_visited = 0
    # Materialize first because removing an empty rPr while walking lxml's
    # live iterator can skip the following sibling run.
    run_elements = [element for element in paragraph_element.iter() if etree.QName(element).localname == "r"]
    for run_element in run_elements:
        runs_visited += 1
        rpr = next((child for child in run_element if etree.QName(child).localname == "rPr"), None)
        if rpr is None:
            continue
        for child in list(rpr):
            if etree.QName(child).localname in removable_run_properties:
                rpr.remove(child)
                run_properties_removed += 1
        if len(rpr) == 0 and not rpr.attrib:
            run_element.remove(rpr)
    return {
        "policy": policy,
        "semantic_role": semantic_role,
        "paragraph_properties_removed": paragraph_properties_removed,
        "runs_visited": runs_visited,
        "run_properties_removed": run_properties_removed,
    }


def _suppress_style_numbering(target: Any) -> Dict[str, Any]:
    """Disable inherited list numbering while preserving a literal source prefix."""

    paragraph_element = getattr(target, "_p", None)
    if paragraph_element is None:
        raise ValueError("suppress_style_numbering requires a paragraph target")
    paragraph_properties = paragraph_element.get_or_add_pPr()
    for child in list(paragraph_properties):
        if etree.QName(child).localname == "numPr":
            paragraph_properties.remove(child)
    numbering_properties = OxmlElement("w:numPr")
    number_id = OxmlElement("w:numId")
    number_id.set(qn("w:val"), "0")
    numbering_properties.append(number_id)
    paragraph_properties.append(numbering_properties)
    return {"suppressed": True, "num_id": 0, "reason": "literal_source_numbering_preserved"}


def _resize_images(target: Any, value: Any) -> Dict[str, Any]:
    if not isinstance(value, dict) or float(value.get("max_width_inches", 0) or 0) <= 0:
        raise ValueError("resize_images requires a positive max_width_inches value")
    paragraph_element = getattr(target, "_p", None)
    if paragraph_element is None:
        raise ValueError("resize_images requires a paragraph target")
    max_width_emu = int(float(value["max_width_inches"]) * 914400)
    extents = [element for element in paragraph_element.iter() if etree.QName(element).localname == "extent"]
    changed = 0
    for extent in extents:
        width = int(extent.get("cx", "0") or 0)
        height = int(extent.get("cy", "0") or 0)
        if width <= max_width_emu or width <= 0 or height <= 0:
            continue
        ratio = max_width_emu / width
        extent.set("cx", str(max_width_emu))
        extent.set("cy", str(max(1, round(height * ratio))))
        changed += 1
    return {
        "max_width_inches": float(value["max_width_inches"]),
        "extent_elements_found": len(extents),
        "extent_elements_resized": changed,
    }


def _repeat_table_header(target: Any, enabled: bool) -> Dict[str, Any]:
    rows = getattr(target, "rows", None)
    if rows is None:
        raise ValueError("repeat_table_header requires a table target")
    if not rows:
        return {"enabled": enabled, "header_rows": 0}
    tr_pr = rows[0]._tr.get_or_add_trPr()
    existing = [child for child in tr_pr if etree.QName(child).localname == "tblHeader"]
    for child in existing:
        tr_pr.remove(child)
    if enabled:
        tr_pr.append(OxmlElement("w:tblHeader"))
    return {"enabled": enabled, "header_rows": 1}


def _finish(result: OperationResult, started: float) -> OperationResult:
    result.duration_ms = round((time.perf_counter() - started) * 1000, 3)
    return result


def _legacy_actual_effects(operation: str, actual_value: Any) -> Dict[str, Any]:
    return {
        "operation": operation,
        "applied": True,
        "style_changed": operation in {"apply_paragraph_style", "apply_table_style"},
        "layout_changed": operation.startswith("set_") or operation in {"resize_images", "repeat_table_header", "clear_direct_formatting"},
        "actual_value": actual_value,
    }
