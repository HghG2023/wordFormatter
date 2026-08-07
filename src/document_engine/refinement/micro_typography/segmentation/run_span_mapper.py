from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from lxml import etree

from .grapheme_segmenter import grapheme_boundaries


@dataclass(frozen=True)
class RunMapEntry:
    run_id: str
    start: int
    end: int
    risk_flags: tuple[str, ...]
    style_fingerprint: str


def map_runs(paragraph_element: Any) -> tuple[str, list[RunMapEntry]]:
    from document_engine.utils.hashing import canonical_hash

    text: list[str] = []
    entries: list[RunMapEntry] = []
    position = 0
    run_index = 0
    for run in (item for item in paragraph_element.iter() if etree.QName(item).localname == "r"):
        chunks: list[str] = []
        risks = _run_risks(run)
        for node in run.iter():
            local = etree.QName(node).localname
            if local == "t":
                chunks.append(node.text or "")
            elif local == "tab":
                chunks.append("\t")
            elif local in {"br", "cr"}:
                chunks.append("\n")
            elif local == "noBreakHyphen":
                chunks.append("‑")
            elif local == "softHyphen":
                chunks.append("\u00ad")
        value = "".join(chunks)
        if not value:
            continue
        rpr = next((child for child in run if etree.QName(child).localname == "rPr"), None)
        fingerprint = canonical_hash(etree.tostring(rpr, encoding="unicode") if rpr is not None else "")
        entries.append(RunMapEntry(f"run_{run_index:04d}", position, position + len(value), tuple(sorted(risks)), fingerprint))
        text.append(value)
        position += len(value)
        run_index += 1
    return "".join(text), entries


def validate_grapheme_span(text: str, start: int, end: int) -> bool:
    boundaries = grapheme_boundaries(text)
    return start in boundaries and end in boundaries


def _run_risks(run: Any) -> set[str]:
    result: set[str] = set()
    current = run.getparent()
    while current is not None and etree.QName(current).localname != "p":
        local = etree.QName(current).localname
        if local in {"hyperlink", "ins", "del", "moveFrom", "moveTo", "sdt", "smartTag"}:
            result.add(local)
        current = current.getparent()
    for node in run.iter():
        local = etree.QName(node).localname
        if local in {
            "drawing", "pict", "object", "fldChar", "instrText", "footnoteReference", "endnoteReference",
            "tab", "br", "cr", "noBreakHyphen", "softHyphen",
        }:
            result.add(local)
        if local.startswith("oMath"):
            result.add("omml")
    return result
