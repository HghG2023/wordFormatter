from __future__ import annotations

from typing import Dict, List

from .schema import RenderTree
from document_engine.template.style_binding_resolver import PARAGRAPH_ROLES, TABLE_ROLES


def validate_render_tree(render_tree: RenderTree) -> List[Dict[str, object]]:
    """Validate operation identity, style binding, and text-preservation policy."""

    issues: List[Dict[str, object]] = []
    if render_tree.root_id not in render_tree.nodes:
        issues.append({"code": "missing_root", "node_id": render_tree.root_id})
    operation_ids: set[str] = set()
    operations = [operation for node in render_tree.nodes.values() for operation in node.operations]
    all_operation_ids = {operation.operation_id for operation in operations}
    from document_engine.renderer.operation_registry import registered_operation_names

    supported_operations = registered_operation_names()
    preserve_text = bool(render_tree.config.get("preserve_text", True))
    strict_scope = render_tree.config.get("scope_policy") == "strict-selected"
    selected_capabilities = set(render_tree.config.get("selected_capabilities", []))
    for node_id, node in render_tree.nodes.items():
        if node.node_id != node_id:
            issues.append({"code": "node_id_key_mismatch", "node_id": node_id})
        operation_names = {operation.operation for operation in node.operations}
        selected_for_write = True
        if strict_scope:
            from document_engine.application.capabilities import node_capability

            selected_for_write = node_capability(node.node_type, node.semantic_role) in selected_capabilities
        if node.semantic_role in PARAGRAPH_ROLES and selected_for_write:
            if not node.render.get("style_binding"):
                issues.append({"code": "style_binding_missing", "node_id": node_id, "semantic_role": node.semantic_role})
            if "apply_paragraph_style" not in operation_names:
                issues.append({"code": "style_apply_operation_missing", "node_id": node_id, "semantic_role": node.semantic_role})
        elif node.semantic_role in TABLE_ROLES and selected_for_write:
            if not node.render.get("style_binding"):
                issues.append({"code": "style_binding_missing", "node_id": node_id, "semantic_role": node.semantic_role})
            if "apply_table_style" not in operation_names:
                issues.append({"code": "style_apply_operation_missing", "node_id": node_id, "semantic_role": node.semantic_role})
        for operation in node.operations:
            handler_name = operation.handler or operation.operation
            if handler_name not in supported_operations:
                issues.append({"code": "render_operation_unsupported", "node_id": node_id, "operation": operation.operation})
            if not operation.operation_id or operation.operation_id in operation_ids:
                issues.append({"code": "operation_id_invalid", "node_id": node_id, "operation_id": operation.operation_id})
            operation_ids.add(operation.operation_id)
            missing_dependencies = sorted(set(operation.depends_on) - all_operation_ids)
            if missing_dependencies:
                issues.append({"code": "operation_dependency_missing", "node_id": node_id, "operation_id": operation.operation_id, "missing": missing_dependencies})
            if operation.origin_intent_id:
                if not operation.idempotency_key or not operation.rollback_group or not operation.expected_effects:
                    issues.append({"code": "refinement_operation_contract_incomplete", "node_id": node_id, "operation_id": operation.operation_id})
                if operation.anchor == "replace_span" and not operation.text_span:
                    issues.append({"code": "replace_span_missing_text_span", "node_id": node_id, "operation_id": operation.operation_id})
            if preserve_text and operation.operation == "set_text":
                issues.append({"code": "preserve_text_violation", "node_id": node_id})
            if operation.operation in {"apply_paragraph_style", "apply_table_style"}:
                value = operation.value or {}
                if not isinstance(value, dict) or not value.get("style_id") or not value.get("style_name"):
                    issues.append({"code": "style_binding_invalid", "node_id": node_id, "operation_id": operation.operation_id})
        for child_id in node.children:
            if child_id not in render_tree.nodes:
                issues.append({"code": "missing_child", "node_id": node_id, "child_id": child_id})
    issues.extend(_dependency_issues(operations))
    return issues


def _dependency_issues(operations):
    dependencies = {item.operation_id: set(item.depends_on) for item in operations}
    indegree = {key: len(value) for key, value in dependencies.items()}
    children = {key: set() for key in dependencies}
    for key, values in dependencies.items():
        for dependency in values:
            if dependency in children:
                children[dependency].add(key)
    ready = sorted(key for key, value in indegree.items() if value == 0)
    visited = 0
    while ready:
        key = ready.pop(0)
        visited += 1
        for child in sorted(children[key]):
            indegree[child] -= 1
            if indegree[child] == 0:
                ready.append(child)
                ready.sort()
    if visited == len(dependencies):
        return []
    return [{"code": "operation_dependency_cycle", "operation_ids": sorted(key for key, value in indegree.items() if value > 0)}]
