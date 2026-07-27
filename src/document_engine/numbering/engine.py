from __future__ import annotations

from typing import Any, Dict

from document_engine.tree.schema import DocumentTree


class NumberingEngine:
    def __init__(self, profile: Dict[str, Any] | None = None) -> None:
        self.profile = profile or {}

    def number(self, tree: DocumentTree) -> Dict[str, Dict[str, Any]]:
        counters: Dict[str, Any] = {"heading": [], "figure": {}, "table": {}, "formula": {}}
        numbers: Dict[str, Dict[str, Any]] = {}
        self._walk(tree, tree.root_id, counters, numbers)
        return numbers

    def _walk(self, tree: DocumentTree, node_id: str, counters: Dict[str, Any], numbers: Dict[str, Dict[str, Any]]) -> None:
        node = tree.nodes[node_id]
        if node.node_type == "heading":
            level = int(node.metadata.get("level", 1))
            while len(counters["heading"]) < level:
                counters["heading"].append(0)
            counters["heading"][level - 1] += 1
            del counters["heading"][level:]
            value = ".".join(str(part) for part in counters["heading"])
            numbers[node.node_id] = {"kind": "heading", "level": level, "value": value, "display": self._format_heading(level, value)}
        elif node.node_type in {"figure", "table", "formula"}:
            chapter = counters["heading"][0] if counters["heading"] else 0
            counters[node.node_type][chapter] = counters[node.node_type].get(chapter, 0) + 1
            index = counters[node.node_type][chapter]
            value = f"{chapter}-{index}" if chapter else str(index)
            numbers[node.node_id] = {"kind": node.node_type, "chapter": chapter, "index": index, "value": value, "display": self._format_asset(node.node_type, value)}
        for child_id in node.children:
            self._walk(tree, child_id, counters, numbers)

    def _format_heading(self, level: int, value: str) -> str:
        fmt = self.profile.get("heading_formats", {}).get(str(level), "{n}")
        return fmt.replace("{n}", value)

    def _format_asset(self, kind: str, value: str) -> str:
        defaults = {"figure": "图{n}", "table": "表{n}", "formula": "({n})"}
        fmt = self.profile.get("asset_formats", {}).get(kind, defaults.get(kind, "{n}"))
        return fmt.replace("{n}", value)

