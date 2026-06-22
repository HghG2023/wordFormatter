from __future__ import annotations

from typing import Dict, List

from .schema import RenderTree


def validate_render_tree(render_tree: RenderTree) -> List[Dict[str, object]]:
    issues: List[Dict[str, object]] = []
    if render_tree.root_id not in render_tree.nodes:
        issues.append({"code": "missing_root", "node_id": render_tree.root_id})
    for node_id, node in render_tree.nodes.items():
        if node.node_id != node_id:
            issues.append({"code": "node_id_key_mismatch", "node_id": node_id})
        if not node.render.get("style") and not node.operations and node.node_type not in {"document", "figure"}:
            issues.append({"code": "render_node_no_style_or_operation", "node_id": node_id})
        for child_id in node.children:
            if child_id not in render_tree.nodes:
                issues.append({"code": "missing_child", "node_id": node_id, "child_id": child_id})
    return issues

