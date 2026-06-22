from __future__ import annotations

from typing import Any, Dict, Optional

from FormatProcess.style_resolver import split_style_candidates
from .render_report import OperationResult
from .source_index import SourceIndex


def execute_operation(operation: Dict[str, Any], target: Any, context: Dict[str, Any]) -> OperationResult:
    op = operation.get("op", "")
    node_id = operation.get("node_id")
    payload = operation.get("payload", {})
    try:
        handler = _HANDLERS.get(op)
        if handler is None:
            return OperationResult(op=op, node_id=node_id, status="failed", message=f"Unknown operation: {op}")
        message = handler(target, payload, context)
        status = "skipped" if message == "skipped" else "success"
        return OperationResult(op=op, node_id=node_id, status=status, message="" if status == "success" else message)
    except Exception as exc:
        return OperationResult(op=op, node_id=node_id, status="failed", message=str(exc))


def target_for_operation(operation: Dict[str, Any], source_index: SourceIndex) -> Optional[Any]:
    return source_index.resolve(operation.get("target_refs", []))


def _set_text(target: Any, payload: Dict[str, Any], context: Dict[str, Any]) -> str:
    text = payload.get("text", "")
    if target is None or not hasattr(target, "Range"):
        return "skipped"
    rng = target.Range
    total_len = rng.End - rng.Start
    if total_len <= 1:
        rng.Text = text
    else:
        doc = context.get("doc")
        if doc is not None:
            text_rng = doc.Range(rng.Start, rng.End - 1)
            text_rng.Delete()
            text_rng.Text = text
        else:
            rng.Text = text
    return "success"


def _apply_paragraph_style(target: Any, payload: Dict[str, Any], context: Dict[str, Any]) -> str:
    if target is None:
        return "skipped"
    style_name = _resolve_style_name(context.get("doc"), payload.get("style_name"))
    if not style_name:
        raise ValueError(f"Style not found: {payload.get('style_name')}")
    target.Style = style_name
    return "success"


def _apply_table_style(target: Any, payload: Dict[str, Any], context: Dict[str, Any]) -> str:
    if target is None:
        return "skipped"
    style_name = _resolve_style_name(context.get("doc"), payload.get("style_name"))
    if not style_name:
        raise ValueError(f"Table style not found: {payload.get('style_name')}")
    target.Style = style_name
    return "success"


def _clear_direct_formatting(target: Any, payload: Dict[str, Any], context: Dict[str, Any]) -> str:
    if target is None or not hasattr(target, "Range"):
        return "skipped"
    try:
        target.Range.Font.Reset()
        target.Range.ParagraphFormat.Reset()
    except Exception:
        target.Range.Font.Reset()
    return "success"


def _set_keep_with_next(target: Any, payload: Dict[str, Any], context: Dict[str, Any]) -> str:
    if target is None or not hasattr(target, "Format"):
        return "skipped"
    target.Format.KeepWithNext = bool(payload.get("enabled", True))
    return "success"


def _set_keep_together(target: Any, payload: Dict[str, Any], context: Dict[str, Any]) -> str:
    if target is None or not hasattr(target, "Format"):
        return "skipped"
    target.Format.KeepTogether = bool(payload.get("enabled", True))
    return "success"


def _set_page_break_before(target: Any, payload: Dict[str, Any], context: Dict[str, Any]) -> str:
    if target is None or not hasattr(target, "Format"):
        return "skipped"
    target.Format.PageBreakBefore = bool(payload.get("enabled", True))
    return "success"


def _center_image(target: Any, payload: Dict[str, Any], context: Dict[str, Any]) -> str:
    if target is None:
        return "skipped"
    rng = getattr(target, "Range", None)
    if rng is not None and hasattr(rng, "ParagraphFormat"):
        rng.ParagraphFormat.Alignment = 1
        return "success"
    if hasattr(target, "Format"):
        target.Format.Alignment = 1
        return "success"
    return "skipped"


def _resize_image_to_max_width(target: Any, payload: Dict[str, Any], context: Dict[str, Any]) -> str:
    if target is None:
        return "skipped"
    max_width = payload.get("max_width_points") or context.get("max_image_width_points")
    if not max_width:
        return "skipped"
    width = getattr(target, "Width", None)
    height = getattr(target, "Height", None)
    if width and width > max_width:
        ratio = max_width / width
        target.Width = max_width
        if payload.get("preserve_ratio", True) and height:
            target.Height = height * ratio
    return "success"


def _repeat_header_row(target: Any, payload: Dict[str, Any], context: Dict[str, Any]) -> str:
    if target is None or not getattr(target, "Rows", None) or target.Rows.Count < 1:
        return "skipped"
    target.Rows(1).HeadingFormat = bool(payload.get("enabled", True))
    return "success"


def _resolve_style_name(doc: Any, requested: Any) -> Optional[str]:
    candidates = split_style_candidates(requested)
    if not candidates:
        return None
    if doc is None:
        return candidates[0]
    for candidate in candidates:
        try:
            doc.Styles(candidate)
            return candidate
        except Exception:
            continue
    return None


_HANDLERS = {
    "set_text": _set_text,
    "apply_paragraph_style": _apply_paragraph_style,
    "apply_table_style": _apply_table_style,
    "clear_direct_formatting": _clear_direct_formatting,
    "set_keep_with_next": _set_keep_with_next,
    "set_keep_together": _set_keep_together,
    "set_page_break_before": _set_page_break_before,
    "center_image": _center_image,
    "resize_image_to_max_width": _resize_image_to_max_width,
    "repeat_header_row": _repeat_header_row,
}
