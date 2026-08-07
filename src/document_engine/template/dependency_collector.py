from __future__ import annotations

from typing import Any, Dict, Iterable

from .style_catalog import StyleCatalog


def collect_style_dependencies(catalog: StyleCatalog, style_ids: Iterable[str]) -> Dict[str, list[Dict[str, Any]]]:
    """Collect the transitive style dependency closure without cycles."""

    by_id = catalog.by_id()
    output: Dict[str, list[Dict[str, Any]]] = {}
    for root_id in style_ids:
        dependencies: list[Dict[str, Any]] = []
        visited: set[str] = set()

        def visit(style_id: str, relation: str) -> None:
            if style_id in visited:
                return
            visited.add(style_id)
            entry = by_id.get(style_id)
            if entry is None:
                dependencies.append({"relation": relation, "style_id": style_id, "status": "missing"})
                return
            if style_id != root_id:
                dependencies.append({"relation": relation, "style_id": style_id, "style_name": entry.style_name, "status": "resolved"})
            for child_relation, child_id in (("basedOn", entry.based_on), ("next", entry.next_style), ("link", entry.linked_style)):
                if child_id:
                    visit(child_id, child_relation)
            if entry.numbering_id is not None:
                dependencies.append({"relation": "numbering", "num_id": entry.numbering_id, "status": "resolved"})

        visit(root_id, "root")
        output[root_id] = dependencies
    return output
