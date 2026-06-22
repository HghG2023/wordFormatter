from __future__ import annotations

from typing import Any, Dict, List

from document_engine.utils.ids import new_id, reset_ids

from .schema import DocumentNode, DocumentTree


def build_document_tree(recognition: Dict[str, Any]) -> DocumentTree:
    reset_ids()
    tree = DocumentTree(metadata={"source_path": recognition.get("source_path")})
    root = DocumentNode(
        node_id=tree.root_id,
        node_type="document",
        parent_id=None,
        provenance={"created_by": "DocumentTreeBuilder"},
        metadata={"generated": True},
    )
    tree.nodes[root.node_id] = root

    heading_stack: List[tuple[int, str]] = []
    last_asset_by_type: Dict[str, str] = {}
    pending_caption_by_type: Dict[str, str] = {}

    for result in recognition.get("results", []):
        best = _best_candidate(result)
        node_type = _node_type(best)
        level = best.get("level") if best else None
        metadata = {"raw_type": result.get("raw_type"), **(best.get("metadata", {}) if best else {})}
        source_refs = [result["source_ref"]] if result.get("source_ref") else []

        if node_type == "heading":
            level = int(level or 1)
            if not heading_stack and level > 1:
                tree.audit_log.append(_audit("warning", "heading_level_repaired", result.get("source_ref"), "First heading level was repaired to 1."))
                metadata["original_level"] = level
                level = 1
            if heading_stack and level > heading_stack[-1][0] + 1:
                metadata["original_level"] = level
                level = heading_stack[-1][0] + 1
                tree.audit_log.append(_audit("warning", "heading_level_repaired", result.get("source_ref"), "Heading level jump was repaired."))
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            parent_id = heading_stack[-1][1] if heading_stack else tree.root_id
            metadata["level"] = level
            node = _make_node(node_type, result, source_refs, metadata)
            tree.add_node(node, parent_id)
            heading_stack.append((level, node.node_id))
            continue

        parent_id = heading_stack[-1][1] if heading_stack else tree.root_id
        node = _make_node(node_type, result, source_refs, metadata)
        tree.add_node(node, parent_id)

        if node_type in {"figure", "table", "formula"}:
            asset_kind = node_type
            last_asset_by_type[asset_kind] = node.node_id
            pending = pending_caption_by_type.pop(asset_kind, None)
            if pending:
                _bind_caption(tree, pending, node.node_id, asset_kind)

        if node_type == "caption":
            caption_type = metadata.get("caption_type", "figure")
            target = last_asset_by_type.get(caption_type)
            if target:
                _bind_caption(tree, node.node_id, target, caption_type)
            else:
                pending_caption_by_type[caption_type] = node.node_id

    for caption_type, caption_id in pending_caption_by_type.items():
        tree.audit_log.append(_audit("warning", "caption_unbound", caption_id, f"No target found for {caption_type} caption."))

    return tree


def _best_candidate(result: Dict[str, Any]) -> Dict[str, Any]:
    candidates = result.get("candidate_types", [])
    if not candidates:
        return {"type": "paragraph", "confidence": 0.5}
    return max(candidates, key=lambda candidate: candidate.get("confidence", 0))


def _node_type(candidate: Dict[str, Any]) -> str:
    node_type = candidate.get("type", "paragraph")
    if node_type == "references":
        return "reference"
    if node_type in {"abstract", "acknowledgement", "toc"}:
        return "section"
    return node_type


def _make_node(node_type: str, result: Dict[str, Any], source_refs: List[str], metadata: Dict[str, Any]) -> DocumentNode:
    candidate = _best_candidate(result)
    return DocumentNode(
        node_id=new_id(node_type),
        node_type=node_type,
        source_refs=source_refs,
        text=result.get("text", ""),
        confidence=float(candidate.get("confidence", result.get("confidence", 0.0))),
        provenance={"detector": candidate.get("detector", result.get("detector", "rule")), "created_by": "DocumentTreeBuilder"},
        metadata=metadata,
    )


def _bind_caption(tree: DocumentTree, caption_id: str, target_id: str, caption_type: str) -> None:
    caption = tree.nodes[caption_id]
    target = tree.nodes[target_id]
    caption.metadata.update({"caption_type": caption_type, "target_node_id": target_id})
    target.metadata["caption_node_id"] = caption_id


def _audit(severity: str, code: str, node_id: str | None, message: str) -> Dict[str, Any]:
    return {"severity": severity, "code": code, "node_id": node_id, "message": message}

