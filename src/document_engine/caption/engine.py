from __future__ import annotations

from typing import Dict, List

from document_engine.tree.schema import DocumentTree


class CaptionEngine:
    def bind(self, tree: DocumentTree) -> List[Dict[str, str]]:
        captions: List[Dict[str, str]] = []
        for node in tree.nodes.values():
            if node.node_type != "caption":
                continue
            target = node.metadata.get("target_node_id")
            caption_type = node.metadata.get("caption_type", "figure")
            if target:
                captions.append({"caption_node_id": node.node_id, "target_node_id": target, "caption_type": caption_type})
        return captions

