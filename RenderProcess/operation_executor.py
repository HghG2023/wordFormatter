from typing import Any, Dict, Optional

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
        handler(target, payload, context)
        return OperationResult(op=op, node_id=node_id, status="success")
    except Exception as exc:
        return OperationResult(op=op, node_id=node_id, status="failed", message=str(exc))


def target_for_operation(operation: Dict[str, Any], source_index: SourceIndex) -> Optional[Any]:
    return source_index.resolve(operation.get("target_refs", []))


def _set_text(target: Any, payload: Dict[str, Any], context: Dict[str, Any]) -> None:
    text = payload.get("text", "")
    if target is None or not hasattr(target, "Range"):
        return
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


def _apply_paragraph_style(target: Any, payload: Dict[str, Any], context: Dict[str, Any]) -> None:
    style_name = payload.get("style_name")
    if style_name and target is not None:
        target.Style = style_name


def _set_keep_with_next(target: Any, payload: Dict[str, Any], context: Dict[str, Any]) -> None:
    if target is not None and hasattr(target, "Format"):
        target.Format.KeepWithNext = bool(payload.get("enabled", True))


def _set_page_break_before(target: Any, payload: Dict[str, Any], context: Dict[str, Any]) -> None:
    if target is not None and hasattr(target, "Format"):
        target.Format.PageBreakBefore = bool(payload.get("enabled", True))


def _center_image(target: Any, payload: Dict[str, Any], context: Dict[str, Any]) -> None:
    paragraph = getattr(target, "Range", None)
    if paragraph is not None and hasattr(paragraph, "ParagraphFormat"):
        paragraph.ParagraphFormat.Alignment = 1


def _resize_image_to_max_width(target: Any, payload: Dict[str, Any], context: Dict[str, Any]) -> None:
    if target is None:
        return
    max_width = payload.get("max_width_points") or context.get("max_image_width_points")
    if not max_width:
        return
    width = getattr(target, "Width", None)
    height = getattr(target, "Height", None)
    if width and width > max_width:
        ratio = max_width / width
        target.Width = max_width
        if payload.get("preserve_ratio", True) and height:
            target.Height = height * ratio


def _repeat_header_row(target: Any, payload: Dict[str, Any], context: Dict[str, Any]) -> None:
    if target is not None and getattr(target, "Rows", None) and target.Rows.Count >= 1:
        target.Rows(1).HeadingFormat = bool(payload.get("enabled", True))


_HANDLERS = {
    "set_text": _set_text,
    "apply_paragraph_style": _apply_paragraph_style,
    "set_keep_with_next": _set_keep_with_next,
    "set_page_break_before": _set_page_break_before,
    "center_image": _center_image,
    "resize_image_to_max_width": _resize_image_to_max_width,
    "repeat_header_row": _repeat_header_row,
}
