from __future__ import annotations

from typing import Dict, List, Set

from document_engine.utils.errors import ValidationError

from .schema import DocumentTree


def validate_document_tree(tree: DocumentTree) -> List[Dict[str, object]]:
    issues: List[Dict[str, object]] = []
    if tree.root_id not in tree.nodes:
        issues.append({"code": "missing_root", "node_id": tree.root_id})
        return issues

    for node_id, node in tree.nodes.items():
        if node.node_id != node_id:
            issues.append({"code": "node_id_key_mismatch", "node_id": node_id})
        if node.parent_id and node.parent_id not in tree.nodes:
            issues.append({"code": "invalid_parent_id", "node_id": node_id, "parent_id": node.parent_id})
        if node.node_type not in {"document", "section", "heading", "paragraph", "list", "figure", "caption", "table", "formula", "reference", "appendix", "header", "footer", "page_break", "section_break"}:
            issues.append({"code": "unknown_node_type", "node_id": node_id, "node_type": node.node_type})
        if node.node_type not in {"document", "section"} and not node.source_refs and not node.metadata.get("generated"):
            issues.append({"code": "missing_source_refs", "node_id": node_id})
        for child_id in node.children:
            child = tree.nodes.get(child_id)
            if child is None:
                issues.append({"code": "missing_child", "node_id": node_id, "child_id": child_id})
            elif child.parent_id != node_id:
                issues.append({"code": "child_parent_mismatch", "node_id": node_id, "child_id": child_id})

    visited: Set[str] = set()
    stack: Set[str] = set()

    def visit(current: str) -> None:
        if current in stack:
            issues.append({"code": "cycle_detected", "node_id": current})
            return
        if current in visited:
            return
        stack.add(current)
        visited.add(current)
        for child_id in tree.nodes[current].children:
            if child_id in tree.nodes:
                visit(child_id)
        stack.remove(current)

    visit(tree.root_id)
    return issues


def assert_valid_document_tree(tree: DocumentTree) -> None:
    issues = validate_document_tree(tree)
    if issues:
        raise ValidationError(f"Invalid DocumentTree: {issues}")

