from __future__ import annotations

from typing import Any, Iterable, Iterator

from lxml import etree


WML_NAMESPACE = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
COORDINATE_SPACE = "wordprocessingml-visible-v1"


def is_wml(element: Any, *local_names: str) -> bool:
    """Return true only for a WordprocessingML element with an allowed local name."""

    try:
        name = etree.QName(element)
    except (TypeError, ValueError):
        return False
    return name.namespace == WML_NAMESPACE and (not local_names or name.localname in local_names)


def visible_token(element: Any) -> str | None:
    """Map one WML node into the shared visible-text coordinate space."""

    if not is_wml(element):
        return None
    local = etree.QName(element).localname
    if local == "t":
        return element.text or ""
    if local == "tab":
        return "\t"
    if local in {"br", "cr"}:
        return "\n"
    if local == "noBreakHyphen":
        return "‑"
    if local == "softHyphen":
        return "\u00ad"
    return None


def iter_visible_tokens(element: Any) -> Iterable[str]:
    for node in element.iter():
        token = visible_token(node)
        if token is not None:
            yield token


def visible_text(element: Any) -> str:
    return "".join(iter_visible_tokens(element))


def iter_wml_runs(element: Any) -> Iterator[Any]:
    for node in element.iter():
        if is_wml(node, "r"):
            yield node
