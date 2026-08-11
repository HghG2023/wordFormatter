from __future__ import annotations

from typing import Dict, List, Set

from document_engine.contracts.semantic_roles import ROLE_REGISTRY
from document_engine.contracts.source_reference import source_id_of
from document_engine.recognition.rule_evidence import explicit_heading_level
from document_engine.utils.errors import ValidationError

from .schema import DocumentTree


def validate_document_tree(tree: DocumentTree) -> List[Dict[str, object]]:
    """Validate reachability, hierarchy, source traceability, and bindings."""

    issues: List[Dict[str, object]] = []
    if tree.root_id not in tree.nodes:
        return [{"code": "missing_root", "node_id": tree.root_id}]
    source_ids: Dict[str, str] = {}
    title_count = 0
    for node_id, node in tree.nodes.items():
        if node.node_id != node_id:
            issues.append({"code": "node_id_key_mismatch", "node_id": node_id})
        if node.parent_id and node.parent_id not in tree.nodes:
            issues.append({"code": "invalid_parent_id", "node_id": node_id, "parent_id": node.parent_id})
        if node.semantic_role and node.semantic_role not in ROLE_REGISTRY:
            issues.append({"code": "unknown_semantic_role", "node_id": node_id, "semantic_role": node.semantic_role})
        if node.node_type == "document_title":
            title_count += 1
        if node.node_type != "document" and not node.source_refs and not node.metadata.get("generated"):
            issues.append({"code": "missing_source_refs", "node_id": node_id})
        for ref in node.source_refs:
            source_id = source_id_of(ref)
            if source_id in source_ids and source_ids[source_id] != node_id:
                issues.append({"code": "source_ref_reused", "node_id": node_id, "other_node_id": source_ids[source_id], "source_id": source_id})
            source_ids[source_id] = node_id
        for child_id in node.children:
            child = tree.nodes.get(child_id)
            if child is None:
                issues.append({"code": "missing_child", "node_id": node_id, "child_id": child_id})
            elif child.parent_id != node_id:
                issues.append({"code": "child_parent_mismatch", "node_id": node_id, "child_id": child_id})
        if node.node_type == "heading" and node.parent_id in tree.nodes:
            parent = tree.nodes[node.parent_id]
            if parent.node_type == "heading" and int(parent.metadata.get("level", 0)) >= int(node.metadata.get("level", 0)):
                issues.append({"code": "heading_parent_level_invalid", "node_id": node_id})
        if node.node_type == "heading":
            encoded_level = explicit_heading_level(node.text)
            actual_level = int(node.metadata.get("level", 0))
            hierarchy_repair_from = node.metadata.get("original_level")
            if encoded_level is not None and encoded_level != actual_level and hierarchy_repair_from != encoded_level:
                issues.append(
                    {
                        "code": "heading_text_level_mismatch",
                        "node_id": node_id,
                        "encoded_level": encoded_level,
                        "actual_level": actual_level,
                    }
                )
        target_id = node.metadata.get("target_node_id")
        if target_id and target_id not in tree.nodes:
            issues.append({"code": "caption_target_missing", "node_id": node_id, "target_node_id": target_id})
        elif target_id and node.node_type == "caption":
            target = tree.nodes[target_id]
            caption_type = str(node.metadata.get("caption_type", ""))
            if target.node_type != caption_type:
                issues.append(
                    {
                        "code": "caption_target_type_mismatch",
                        "node_id": node_id,
                        "target_node_id": target_id,
                        "caption_type": caption_type,
                        "target_type": target.node_type,
                    }
                )
            caption_ids = target.metadata.get("caption_node_ids")
            if caption_ids is None:
                caption_ids = [target.metadata.get("caption_node_id")] if target.metadata.get("caption_node_id") else []
            if not isinstance(caption_ids, list) or node_id not in caption_ids:
                issues.append({"code": "caption_binding_not_reciprocal", "node_id": node_id, "target_node_id": target_id})
        caption_ids = node.metadata.get("caption_node_ids")
        if caption_ids is not None:
            if not isinstance(caption_ids, list):
                issues.append({"code": "caption_node_ids_invalid", "node_id": node_id})
            else:
                normalized = [str(item) for item in caption_ids]
                if len(normalized) != len(set(normalized)):
                    issues.append({"code": "caption_node_ids_duplicate", "node_id": node_id})
                if normalized and node.metadata.get("caption_node_id") != normalized[0]:
                    issues.append({"code": "caption_primary_mismatch", "node_id": node_id})
                for caption_id in normalized:
                    caption = tree.nodes.get(caption_id)
                    if caption is None:
                        issues.append({"code": "caption_node_missing", "node_id": node_id, "caption_node_id": caption_id})
                    elif caption.node_type != "caption" or caption.metadata.get("target_node_id") != node_id:
                        issues.append({"code": "caption_binding_not_reciprocal", "node_id": caption_id, "target_node_id": node_id})
    if title_count > 1:
        issues.append({"code": "document_title_not_unique", "count": title_count})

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
    for node_id in sorted(set(tree.nodes) - visited):
        issues.append({"code": "unreachable_node", "node_id": node_id})
    return issues


def assert_valid_document_tree(tree: DocumentTree) -> None:
    issues = validate_document_tree(tree)
    if issues:
        raise ValidationError(f"Invalid DocumentTree: {issues}")
