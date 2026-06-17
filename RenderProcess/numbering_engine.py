from copy import deepcopy
from typing import Any, Dict, List


def number_document(document_tree: Dict[str, Any], numbering_profile: Dict[str, Any] = None) -> Dict[str, Any]:
    profile = numbering_profile or {}
    counters = {"heading": [], "figure": {}, "table": {}, "formula": {}}
    numbering: Dict[str, Any] = {}

    for section in document_tree.get("sections", []):
        _walk_nodes(section.get("body", {}).get("children", []), counters, numbering, profile)

    return {
        "version": "numbering-v1",
        "profile": deepcopy(profile),
        "nodes": numbering,
    }


def _walk_nodes(
    nodes: List[Dict[str, Any]],
    counters: Dict[str, Any],
    numbering: Dict[str, Any],
    profile: Dict[str, Any],
) -> None:
    for node in nodes:
        node_type = node.get("type")
        if node_type == "heading":
            _number_heading(node, counters, numbering, profile)
        elif node_type in {"figure", "table", "formula"}:
            _number_asset(node, counters, numbering, profile)
        _walk_nodes(node.get("children", []), counters, numbering, profile)


def _number_heading(node: Dict[str, Any], counters: Dict[str, Any], numbering: Dict[str, Any], profile: Dict[str, Any]) -> None:
    level = int(node.get("level") or 1)
    heading_counters = counters["heading"]
    while len(heading_counters) < level:
        heading_counters.append(0)
    heading_counters[level - 1] += 1
    del heading_counters[level:]

    value = ".".join(str(v) for v in heading_counters)
    numbering[node["id"]] = {
        "kind": "heading",
        "level": level,
        "value": value,
        "display": _format_heading(value, level, profile),
    }


def _number_asset(node: Dict[str, Any], counters: Dict[str, Any], numbering: Dict[str, Any], profile: Dict[str, Any]) -> None:
    kind = node.get("type")
    chapter = counters["heading"][0] if counters["heading"] else 0
    counters[kind][chapter] = counters[kind].get(chapter, 0) + 1
    index = counters[kind][chapter]
    value = f"{chapter}-{index}" if chapter else str(index)
    numbering[node["id"]] = {
        "kind": kind,
        "chapter": chapter,
        "index": index,
        "value": value,
        "display": _format_asset(kind, value, profile),
    }


def _format_heading(value: str, level: int, profile: Dict[str, Any]) -> str:
    heading_formats = profile.get("heading_formats", {})
    fmt = heading_formats.get(str(level)) or heading_formats.get(level)
    if fmt:
        return fmt.replace("{n}", value)
    return value


def _format_asset(kind: str, value: str, profile: Dict[str, Any]) -> str:
    formats = profile.get("asset_formats", {})
    fmt = formats.get(kind)
    if fmt:
        return fmt.replace("{n}", value)
    defaults = {"figure": "Figure {n}", "table": "Table {n}", "formula": "({n})"}
    return defaults.get(kind, value).replace("{n}", value)
