from __future__ import annotations

from collections import defaultdict
from typing import Iterable, Mapping


class DependencyGraphError(ValueError):
    pass


def topological_sort(dependencies: Mapping[str, Iterable[str]]) -> list[str]:
    """Stable Kahn sort with explicit missing and cycle diagnostics."""

    graph = {name: set(values) for name, values in dependencies.items()}
    missing = sorted({value for values in graph.values() for value in values if value not in graph})
    if missing:
        raise DependencyGraphError(f"Missing dependencies: {missing}")
    children: dict[str, set[str]] = defaultdict(set)
    indegree = {name: len(values) for name, values in graph.items()}
    for name, values in graph.items():
        for dependency in values:
            children[dependency].add(name)
    ready = sorted(name for name, count in indegree.items() if count == 0)
    output: list[str] = []
    while ready:
        name = ready.pop(0)
        output.append(name)
        for child in sorted(children[name]):
            indegree[child] -= 1
            if indegree[child] == 0:
                ready.append(child)
                ready.sort()
    if len(output) != len(graph):
        cyclic = sorted(name for name, count in indegree.items() if count > 0)
        raise DependencyGraphError(f"Dependency cycle detected: {cyclic}")
    return output
