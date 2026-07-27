from __future__ import annotations

from typing import Dict, List

from .schema import RenderTree
from document_engine.template.style_binding_resolver import PARAGRAPH_ROLES, TABLE_ROLES


SUPPORTED_OPERATIONS = {
    "apply_paragraph_style",
    "apply_table_style",
    "set_keep_with_next",
    "set_keep_together",
    "set_page_break_before",
    "set_alignment",
    "clear_direct_formatting",
    "suppress_style_numbering",
    "preserve_object",
    "set_text",
    "resize_images",
    "repeat_table_header",
}


def validate_render_tree(render_tree: RenderTree) -> List[Dict[str, object]]:
    """Validate operation identity, style binding, and text-preservation policy."""

    issues: List[Dict[str, object]] = []
    if render_tree.root_id not in render_tree.nodes:
        issues.append({"code": "missing_root", "node_id": render_tree.root_id})
    operation_ids: set[str] = set()
    preserve_text = bool(render_tree.config.get("preserve_text", True))
    for node_id, node in render_tree.nodes.items():
        if node.node_id != node_id:
            issues.append({"code": "node_id_key_mismatch", "node_id": node_id})
        operation_names = {operation.operation for operation in node.operations}
        if node.semantic_role in PARAGRAPH_ROLES:
            if not node.render.get("style_binding"):
                issues.append({"code": "style_binding_missing", "node_id": node_id, "semantic_role": node.semantic_role})
            if "apply_paragraph_style" not in operation_names:
                issues.append({"code": "style_apply_operation_missing", "node_id": node_id, "semantic_role": node.semantic_role})
        elif node.semantic_role in TABLE_ROLES:
            if not node.render.get("style_binding"):
                issues.append({"code": "style_binding_missing", "node_id": node_id, "semantic_role": node.semantic_role})
            if "apply_table_style" not in operation_names:
                issues.append({"code": "style_apply_operation_missing", "node_id": node_id, "semantic_role": node.semantic_role})
        for operation in node.operations:
            if operation.operation not in SUPPORTED_OPERATIONS:
                issues.append({"code": "render_operation_unsupported", "node_id": node_id, "operation": operation.operation})
            if not operation.operation_id or operation.operation_id in operation_ids:
                issues.append({"code": "operation_id_invalid", "node_id": node_id, "operation_id": operation.operation_id})
            operation_ids.add(operation.operation_id)
            if preserve_text and operation.operation == "set_text":
                issues.append({"code": "preserve_text_violation", "node_id": node_id})
            if operation.operation in {"apply_paragraph_style", "apply_table_style"}:
                value = operation.value or {}
                if not isinstance(value, dict) or not value.get("style_id") or not value.get("style_name"):
                    issues.append({"code": "style_binding_invalid", "node_id": node_id, "operation_id": operation.operation_id})
        for child_id in node.children:
            if child_id not in render_tree.nodes:
                issues.append({"code": "missing_child", "node_id": node_id, "child_id": child_id})
    return issues
