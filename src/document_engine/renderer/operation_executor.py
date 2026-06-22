from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict

from docx.enum.text import WD_ALIGN_PARAGRAPH


@dataclass
class OperationResult:
    operation: str
    node_id: str | None
    source_refs: list[str]
    status: str
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def execute_operation(operation: Dict[str, Any], indexes: Dict[str, Any]) -> OperationResult:
    op = operation.get("operation")
    source_refs = operation.get("source_refs", [])
    node_id = operation.get("node_id")
    try:
        target = _resolve(source_refs, indexes)
        if op in {"insert_toc", "insert_field", "insert_header", "insert_footer", "set_numbering", "set_caption_text"}:
            return OperationResult(op, node_id, source_refs, "unsupported", "Operation interface is reserved for OOXML/Word COM backend.")
        if target is None and op not in {"apply_table_style", "repeat_table_header"}:
            return OperationResult(op, node_id, source_refs, "skipped", "No source target found.")
        if op == "set_text":
            target.text = str(operation.get("value", ""))
        elif op == "apply_paragraph_style":
            target.style = _resolve_style(target, operation.get("value"))
        elif op == "clear_direct_formatting":
            for run in getattr(target, "runs", []):
                run.bold = None
                run.italic = None
                run.underline = None
        elif op == "set_keep_with_next":
            if not hasattr(target, "paragraph_format"):
                return OperationResult(op, node_id, source_refs, "unsupported", "Target does not expose paragraph formatting.")
            target.paragraph_format.keep_with_next = bool(operation.get("value", True))
        elif op == "set_keep_together":
            if not hasattr(target, "paragraph_format"):
                return OperationResult(op, node_id, source_refs, "unsupported", "Target does not expose paragraph formatting.")
            target.paragraph_format.keep_together = bool(operation.get("value", True))
        elif op == "set_page_break_before":
            if not hasattr(target, "paragraph_format"):
                return OperationResult(op, node_id, source_refs, "unsupported", "Target does not expose paragraph formatting.")
            target.paragraph_format.page_break_before = bool(operation.get("value", True))
        elif op == "center_image":
            target.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif op == "resize_image":
            return OperationResult(op, node_id, source_refs, "unsupported", "python-docx cannot reliably map extracted image refs back to inline shapes.")
        elif op == "apply_table_style":
            table = _resolve_table(source_refs, indexes)
            if table is None:
                return OperationResult(op, node_id, source_refs, "skipped", "No table target found.")
            if operation.get("value"):
                table.style = _resolve_style(table, operation.get("value"))
        elif op == "repeat_table_header":
            return OperationResult(op, node_id, source_refs, "unsupported", "Repeat table header needs OOXML/Word COM backend.")
        else:
            return OperationResult(op, node_id, source_refs, "unsupported", f"Unknown operation: {op}")
        return OperationResult(op, node_id, source_refs, "success")
    except Exception as exc:
        return OperationResult(op, node_id, source_refs, "failed", str(exc))


def _resolve(source_refs: list[str], indexes: Dict[str, Any]) -> Any:
    for ref in source_refs:
        if ref in indexes:
            return indexes[ref]
    return None


def _resolve_table(source_refs: list[str], indexes: Dict[str, Any]) -> Any:
    for ref in source_refs:
        if ref.startswith("table:") and ref in indexes:
            return indexes[ref]
    return None


def _resolve_style(target: Any, requested: Any) -> str:
    candidates = [part.strip() for part in str(requested or "").replace("，", ",").split(",") if part.strip()]
    if not candidates:
        raise ValueError("Style name is empty.")
    document = getattr(getattr(target, "_parent", None), "part", None)
    for candidate in candidates:
        try:
            target.style = candidate
            return candidate
        except Exception:
            continue
    return candidates[0]
