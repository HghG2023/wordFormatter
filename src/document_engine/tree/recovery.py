from __future__ import annotations

from .schema import DocumentTree


def recover_document_tree(tree: DocumentTree) -> DocumentTree:
    """Repair deterministic structural defects and record every mutation."""

    title_ids = [node.node_id for node in tree.nodes.values() if node.node_type == "document_title"]
    if len(title_ids) > 1:
        tree.audit_log.append(
            {
                "code": "TITLE_CONFLICT",
                "status": "review_required",
                "node_ids": title_ids,
                "message": "Multiple document title nodes remain after decision resolution.",
            }
        )
    for node in list(tree.nodes.values()):
        if node.node_id == tree.root_id:
            continue
        if node.parent_id not in tree.nodes:
            original_parent = node.parent_id
            node.parent_id = tree.root_id
            if node.node_id not in tree.nodes[tree.root_id].children:
                tree.nodes[tree.root_id].children.append(node.node_id)
            tree.audit_log.append(
                {
                    "code": "orphan_node_reattached",
                    "status": "repaired",
                    "node_id": node.node_id,
                    "original_parent_id": original_parent,
                    "resolved_parent_id": tree.root_id,
                }
            )
        if not node.source_refs and not node.metadata.get("generated"):
            node.metadata["review_required"] = True
            reasons = node.metadata.setdefault("review_reasons", [])
            if "source_ref_missing" not in reasons:
                reasons.append("source_ref_missing")
            tree.audit_log.append({"code": "SOURCE_REF_UNRESOLVED", "status": "review_required", "node_id": node.node_id})
    return tree
