from __future__ import annotations

import re
from typing import Dict, List, Tuple

from document_engine.tree.schema import DocumentTree


class ReferenceEngine:
    ASSET_PATTERN = re.compile(r"(?P<kind>图|表|公式)\s*(?P<number>\d+(?:[-.．]\d+)*)")
    CHAPTER_PATTERN = re.compile(r"第\s*(?P<number>\d+)\s*章")
    HEADING_PREFIX = re.compile(r"^\s*(?P<number>\d+(?:[.．]\d+)*)")

    def detect(self, tree: DocumentTree) -> List[Dict[str, object]]:
        refs: List[Dict[str, object]] = []
        targets = self._target_index(tree)
        for node in tree.nodes.values():
            if node.node_type != "paragraph":
                continue
            matches: List[Tuple[str, str, str]] = []
            for match in self.ASSET_PATTERN.finditer(node.text):
                matches.append((match.group(0), match.group("kind"), _normalize_number(match.group("number"))))
            for match in self.CHAPTER_PATTERN.finditer(node.text):
                matches.append((match.group(0), "heading", _normalize_number(match.group("number"))))
            for text, kind, number in matches:
                candidates = targets.get((kind, number), [])
                resolved = len(candidates) == 1
                refs.append(
                    {
                        "source_node_id": node.node_id,
                        "text": text,
                        "kind": kind,
                        "identifier": number,
                        "resolved": resolved,
                        "status": "resolved" if resolved else ("ambiguous" if candidates else "unresolved"),
                        "target_node_id": candidates[0] if resolved else None,
                        "candidate_target_node_ids": list(candidates),
                    }
                )
        return refs

    def _target_index(self, tree: DocumentTree) -> Dict[Tuple[str, str], List[str]]:
        targets: Dict[Tuple[str, str], List[str]] = {}
        for node in tree.nodes.values():
            if node.node_type == "caption":
                match = self.ASSET_PATTERN.match(node.text)
                if not match:
                    continue
                kind = match.group("kind")
                targets.setdefault((kind, _normalize_number(match.group("number"))), []).append(node.node_id)
            elif node.node_type == "heading":
                match = self.HEADING_PREFIX.match(node.text)
                if match:
                    targets.setdefault(("heading", _normalize_number(match.group("number"))), []).append(node.node_id)
        return targets


def _normalize_number(value: str) -> str:
    return re.sub(r"\s+", "", value).replace("．", ".")

