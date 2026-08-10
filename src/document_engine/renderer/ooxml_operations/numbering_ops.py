from __future__ import annotations

import hashlib
import json
from typing import Any, Dict

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from document_engine.renderer.source_locator import SourceLocator

from .base import execute_safely, first_source_ref


class NumberingOperationHandler:
    capabilities = frozenset({"numbering.multilevel", "numbering.list", "numbering.appendix"})
    composable = False

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            if not isinstance(locator_or_indexes, SourceLocator):
                raise ValueError("Numbering operations require SourceLocator")
            locator = locator_or_indexes
            paragraph = locator.resolve(first_source_ref(operation), expected_kind="paragraph", verify_fingerprint=False)
            current = _current_num_id(paragraph._p) or _style_num_id(paragraph)
            if current not in {None, "0"}:
                return {"status": "reused", "num_id": int(current), "source": "existing_or_template"}, {"numbering_definition_delta": 0}, [{"kind": "numbering", "status": "reused", "num_id": current}]
            value = dict(operation.get("value") or {})
            is_heading = operation.get("operation") == "numbering.apply_heading"
            fallback = dict(value.get("fallback") or {})
            if is_heading and not fallback.get("enabled", True):
                raise ValueError("The template has no heading numbering and configured fallback numbering is disabled")
            marker_basis = {
                "kind": "heading" if is_heading else "list",
                "scheme": value.get("scheme") if is_heading else value.get("role", "list"),
                "fallback": fallback,
            }
            marker = f"WordFormatter {hashlib.sha256(json.dumps(marker_basis, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()[:20]}"
            levels = dict(fallback.get("levels") or {}) if is_heading else {"1": fallback}
            num_id, created = _ensure_numbering(locator, marker, heading=is_heading, levels=levels)
            level = max(0, min(8, int(value.get("level", 1)) - 1)) if is_heading else 0
            _apply_num_pr(paragraph._p, num_id, level)
            return {"status": "written", "num_id": num_id, "level": level}, {"numbering_definition_delta": 1 if created else 0}, [{"kind": "numbering", "status": "written", "num_id": num_id, "level": level}]

        return execute_safely(operation, run)


def _ensure_numbering(
    locator: SourceLocator, marker: str, *, heading: bool, appendix: bool = False,
    levels: Dict[str, Any] | None = None,
) -> tuple[int, bool]:
    numbering = locator.document.part.numbering_part.element
    for abstract in numbering:
        if etree.QName(abstract).localname != "abstractNum":
            continue
        name = next((child for child in abstract if etree.QName(child).localname == "name" and _attr(child, "val") == marker), None)
        if name is None:
            continue
        abstract_id = _attr(abstract, "abstractNumId")
        for num in numbering:
            if etree.QName(num).localname != "num":
                continue
            reference = next((child for child in num if etree.QName(child).localname == "abstractNumId"), None)
            if reference is not None and _attr(reference, "val") == abstract_id:
                return int(_attr(num, "numId") or 0), False
    abstract_ids = [int(value) for element in numbering if etree.QName(element).localname == "abstractNum" for value in [_attr(element, "abstractNumId")] if value and value.isdigit()]
    num_ids = [int(value) for element in numbering if etree.QName(element).localname == "num" for value in [_attr(element, "numId")] if value and value.isdigit()]
    abstract_id = max(abstract_ids, default=-1) + 1
    num_id = max(num_ids, default=0) + 1
    abstract = OxmlElement("w:abstractNum")
    abstract.set(qn("w:abstractNumId"), str(abstract_id))
    name = OxmlElement("w:name")
    name.set(qn("w:val"), marker)
    abstract.append(name)
    multi = OxmlElement("w:multiLevelType")
    multi.set(qn("w:val"), "multilevel" if heading else "singleLevel")
    abstract.append(multi)
    level_count = 9 if heading else 1
    for level in range(level_count):
        configured = dict((levels or {}).get(str(level + 1), {}))
        abstract.append(_level_definition(level, heading=heading, appendix=appendix, configured=configured))
    num = OxmlElement("w:num")
    num.set(qn("w:numId"), str(num_id))
    reference = OxmlElement("w:abstractNumId")
    reference.set(qn("w:val"), str(abstract_id))
    num.append(reference)
    first_num_index = next((index for index, child in enumerate(numbering) if etree.QName(child).localname == "num"), len(numbering))
    numbering.insert(first_num_index, abstract)
    numbering.append(num)
    return num_id, True


def _level_definition(level: int, *, heading: bool, appendix: bool = False, configured: Dict[str, Any] | None = None) -> Any:
    configured = dict(configured or {})
    node = OxmlElement("w:lvl")
    node.set(qn("w:ilvl"), str(level))
    start = OxmlElement("w:start")
    start.set(qn("w:val"), str(max(1, int(configured.get("start", 1)))))
    node.append(start)
    num_fmt = OxmlElement("w:numFmt")
    default_format = "upperLetter" if appendix and level == 0 else "decimal" if heading else "bullet"
    num_fmt.set(qn("w:val"), str(configured.get("number_format", default_format)))
    node.append(num_fmt)
    text = OxmlElement("w:lvlText")
    default_text = ".".join(f"%{index}" for index in range(1, level + 2)) if heading else "•"
    text.set(qn("w:val"), str(configured.get("level_text", default_text)))
    node.append(text)
    suffix = OxmlElement("w:suff")
    suffix.set(qn("w:val"), str(configured.get("suffix", "tab")))
    node.append(suffix)
    restart = configured.get("restart_after_level")
    if restart is not None:
        restart_node = OxmlElement("w:lvlRestart")
        restart_node.set(qn("w:val"), str(max(0, int(restart))))
        node.append(restart_node)
    justification = OxmlElement("w:lvlJc")
    justification.set(qn("w:val"), str(configured.get("alignment", "left")))
    node.append(justification)
    paragraph_properties = OxmlElement("w:pPr")
    tabs = OxmlElement("w:tabs")
    tab = OxmlElement("w:tab")
    tab.set(qn("w:val"), "num")
    tab.set(qn("w:pos"), str(int(configured.get("tab_twips", 720 + level * 360))))
    tabs.append(tab)
    paragraph_properties.append(tabs)
    indent = OxmlElement("w:ind")
    indent.set(qn("w:left"), str(int(configured.get("left_twips", 720 + level * 360))))
    indent.set(qn("w:hanging"), str(int(configured.get("hanging_twips", 360))))
    paragraph_properties.append(indent)
    node.append(paragraph_properties)
    return node


def _apply_num_pr(paragraph: Any, num_id: int, level: int) -> None:
    ppr = paragraph.get_or_add_pPr()
    for child in list(ppr):
        if etree.QName(child).localname == "numPr":
            ppr.remove(child)
    num_pr = OxmlElement("w:numPr")
    ilvl = OxmlElement("w:ilvl")
    ilvl.set(qn("w:val"), str(level))
    identifier = OxmlElement("w:numId")
    identifier.set(qn("w:val"), str(num_id))
    num_pr.extend([ilvl, identifier])
    ppr.append(num_pr)


def _current_num_id(paragraph: Any) -> str | None:
    for element in paragraph.iter():
        if etree.QName(element).localname == "numId":
            return _attr(element, "val")
    return None


def _style_num_id(paragraph: Any) -> str | None:
    style = getattr(paragraph, "style", None)
    visited: set[str] = set()
    while style is not None and str(getattr(style, "style_id", "")) not in visited:
        visited.add(str(getattr(style, "style_id", "")))
        value = _current_num_id(style._element)
        if value not in {None, "0"}:
            return value
        style = getattr(style, "base_style", None)
    return None


def _attr(element: Any, name: str) -> str | None:
    for key, value in element.attrib.items():
        if etree.QName(key).localname == name:
            return str(value)
    return None
