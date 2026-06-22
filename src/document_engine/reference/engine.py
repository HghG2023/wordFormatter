from __future__ import annotations

import re
from typing import Dict, List

from document_engine.tree.schema import DocumentTree


class ReferenceEngine:
    PATTERN = re.compile(r"(图|表|公式|第)\s*\d+(?:[-.]\d+)?")

    def detect(self, tree: DocumentTree) -> List[Dict[str, object]]:
        refs = []
        known = {node.text for node in tree.nodes.values() if node.node_type in {"caption", "heading"}}
        for node in tree.nodes.values():
            if node.node_type != "paragraph":
                continue
            for match in self.PATTERN.findall(node.text):
                refs.append({"source_node_id": node.node_id, "kind": match, "resolved": bool(known)})
        return refs

