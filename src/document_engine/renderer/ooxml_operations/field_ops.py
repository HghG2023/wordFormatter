from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from document_engine.refinement.contracts import TextSpan
from document_engine.renderer.source_locator import ResolvedRunSpan, SourceLocator
from document_engine.utils.errors import SourceReferenceError

from .base import execute_safely, first_source_ref


class FieldOperationHandler:
    capabilities = frozenset({"field.seq", "field.ref", "field.pageref", "run_span.replace"})
    composable = False

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            locator = _locator(locator_or_indexes)
            value = dict(operation.get("value") or {})
            instruction = " ".join(str(value.get("instruction", "")).split())
            if not instruction:
                raise ValueError("Field operation requires an instruction")
            span = _span(operation)
            resolved = locator.resolve_run_span(first_source_ref(operation), span)
            if resolved.risk_flags:
                raise SourceReferenceError(
                    "Field replacement overlaps protected run structures.",
                    details={"operation_id": operation.get("operation_id"), "risk_flags": list(resolved.risk_flags)},
                )
            expected_text = str(operation.get("preconditions", {}).get("expected_text", ""))
            if expected_text and resolved.visible_text[span.start:span.end] != expected_text:
                raise SourceReferenceError("Field span text precondition changed.", details={"operation_id": operation.get("operation_id")})
            existing = locator.resolve_field(instruction_contains=instruction)
            if existing:
                return {"status": "reused", "instruction": instruction}, {"field_delta": {}}, [{"kind": "field", "status": "reused", "instruction": instruction}]
            details = _replace_with_field(
                resolved,
                instruction,
                str(value.get("cached_result", "")),
            )
            field_type = instruction.split(" ", 1)[0].upper()
            return details, {"field_delta": {field_type: 1}, "visible_field_result_change_allowed": True}, [{"kind": "field", "status": "written", "instruction": instruction}]

        return execute_safely(operation, run)


class TextSpanOperationHandler:
    capabilities = frozenset({"run_span.replace", "typography.safe_fix"})
    composable = False

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            locator = _locator(locator_or_indexes)
            span = _span(operation)
            resolved = locator.resolve_run_span(first_source_ref(operation), span)
            if resolved.risk_flags:
                raise SourceReferenceError("Text replacement overlaps protected run structures.", details={"risk_flags": list(resolved.risk_flags)})
            value = dict(operation.get("value") or {})
            expected = str(value.get("expected_text", operation.get("preconditions", {}).get("expected_text", "")))
            actual = resolved.visible_text[span.start:span.end]
            if expected and actual != expected:
                if actual == str(value.get("text", "")):
                    return {"status": "reused", "text_length": len(actual)}, {"literal_text_changed": False}, [{"kind": "span", "status": "reused"}]
                raise SourceReferenceError("Text span precondition changed.", details={"expected_length": len(expected), "actual_length": len(actual)})
            replacement = str(value.get("text", ""))
            _replace_with_text(resolved, replacement)
            return {"status": "written", "before_length": len(actual), "after_length": len(replacement)}, {"literal_text_changed": actual != replacement}, [{"kind": "span", "start": span.start, "end": span.end}]

        return execute_safely(operation, run)


class TocOperationHandler:
    capabilities = frozenset({"field.toc", "paragraph.insert"})
    composable = False

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            locator = _locator(locator_or_indexes)
            existing = locator.resolve_field(field_type="TOC")
            if existing:
                return {"status": "reused", "toc_count": len(existing)}, {"field_delta": {}, "paragraph_delta": 0}, [{"kind": "toc", "status": "reused"}]
            target = locator.resolve_anchor_after(first_source_ref(operation))
            if etree.QName(target).localname != "p":
                raise SourceReferenceError("TOC anchor is not a paragraph.")
            value = dict(operation.get("value") or {})
            paragraph = OxmlElement("w:p")
            # A private, deterministic rsid marks engine-owned infrastructure.
            # The parser excludes only this marker on subsequent runs; an
            # author-created TOC paragraph remains a first-class source block.
            paragraph.set(qn("w:rsidR"), "F0F0F0F1")
            for run in _field_runs(str(value.get("instruction", "TOC \\o \"1-3\" \\h \\z \\u")), str(value.get("cached_result", "")), None):
                paragraph.append(run)
            target.addnext(paragraph)
            locator.register_generated("generated:toc", paragraph)
            return {"status": "written"}, {"field_delta": {"TOC": 1}, "paragraph_delta": 1}, [{"kind": "toc", "status": "written"}]

        return execute_safely(operation, run)


def _replace_with_text(resolved: ResolvedRunSpan, replacement: str) -> None:
    selected = list(resolved.nodes)
    if not selected and resolved.span.length:
        raise SourceReferenceError("Replacement span has no text nodes")
    if resolved.span.length == 0:
        raise SourceReferenceError("Zero-length text insertion is not supported by replace_span")
    first, last = selected[0], selected[-1]
    if first.element is last.element:
        prefix = first.text[: resolved.span.start - first.start]
        suffix = first.text[resolved.span.end - first.start :]
        first.element.text = prefix + replacement + suffix
        _preserve_space(first.element)
        return
    prefix = first.text[: resolved.span.start - first.start]
    suffix = last.text[resolved.span.end - last.start :]
    first.element.text = prefix + replacement
    last.element.text = suffix
    _preserve_space(first.element)
    _preserve_space(last.element)
    for item in selected[1:-1]:
        item.element.text = ""


def _replace_with_field(resolved: ResolvedRunSpan, instruction: str, cached_result: str) -> Dict[str, Any]:
    selected = list(resolved.nodes)
    if not selected or resolved.span.length == 0:
        raise SourceReferenceError("Field replacement requires a non-empty text span")
    first, last = selected[0], selected[-1]
    first_run = first.run
    last_run = last.run
    if first_run is None or last_run is None:
        raise SourceReferenceError("Field span is not contained by normal runs")
    rpr = next((deepcopy(child) for child in first_run if etree.QName(child).localname == "rPr"), None)
    same_run = first_run is last_run
    if same_run:
        run_nodes = [item for item in _paragraph_text_nodes(resolved) if item.run is first_run]
        run_start = min(item.start for item in run_nodes)
        run_end = max(item.end for item in run_nodes)
        prefix = resolved.visible_text[run_start : resolved.span.start]
        suffix = resolved.visible_text[resolved.span.end : run_end]
        for item in run_nodes:
            item.element.text = ""
        run_nodes[0].element.text = prefix
        _preserve_space(run_nodes[0].element)
        cursor = first_run
        for field_run in _field_runs(instruction, cached_result, rpr):
            cursor.addnext(field_run)
            cursor = field_run
        if suffix:
            suffix_run = OxmlElement("w:r")
            if rpr is not None:
                suffix_run.append(deepcopy(rpr))
            text = OxmlElement("w:t")
            text.text = suffix
            _preserve_space(text)
            suffix_run.append(text)
            cursor.addnext(suffix_run)
    else:
        prefix = first.text[: resolved.span.start - first.start]
        suffix = last.text[resolved.span.end - last.start :]
        first.element.text = prefix
        last.element.text = suffix
        _preserve_space(first.element)
        _preserve_space(last.element)
        for item in selected[1:-1]:
            item.element.text = ""
        cursor = first_run
        for field_run in _field_runs(instruction, cached_result, rpr):
            cursor.addnext(field_run)
            cursor = field_run
    return {"status": "written", "instruction": instruction, "cached_result_length": len(cached_result)}


def _field_runs(instruction: str, cached_result: str, rpr: Any) -> list[Any]:
    begin_run = _run_with_rpr(rpr)
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    begin_run.append(begin)
    instruction_run = _run_with_rpr(rpr)
    instruction_node = OxmlElement("w:instrText")
    instruction_node.set(qn("xml:space"), "preserve")
    instruction_node.text = f" {instruction.strip()} "
    instruction_run.append(instruction_node)
    separate_run = _run_with_rpr(rpr)
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    separate_run.append(separate)
    result_run = _run_with_rpr(rpr)
    result_node = OxmlElement("w:t")
    result_node.text = cached_result
    _preserve_space(result_node)
    result_run.append(result_node)
    end_run = _run_with_rpr(rpr)
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    end_run.append(end)
    return [begin_run, instruction_run, separate_run, result_run, end_run]


def _run_with_rpr(rpr: Any) -> Any:
    run = OxmlElement("w:r")
    if rpr is not None:
        run.append(deepcopy(rpr))
    return run


def _paragraph_text_nodes(resolved: ResolvedRunSpan):
    locator_nodes = []
    position = 0
    for node in resolved.paragraph._p.iter():
        local = etree.QName(node).localname
        if local == "t":
            text = node.text or ""
        elif local == "tab":
            text = "\t"
        elif local in {"br", "cr"}:
            text = "\n"
        else:
            continue
        run = node
        while run is not None and etree.QName(run).localname != "r":
            run = run.getparent()
        from document_engine.renderer.source_locator import ResolvedTextNode

        locator_nodes.append(ResolvedTextNode(node, run, position, position + len(text), text))
        position += len(text)
    return locator_nodes


def _span(operation: Dict[str, Any]) -> TextSpan:
    value = operation.get("text_span")
    if not isinstance(value, dict):
        raise ValueError("replace_span operation requires text_span")
    return TextSpan(int(value["start"]), int(value["end"]))


def _preserve_space(element: Any) -> None:
    text = element.text or ""
    if text.startswith(" ") or text.endswith(" ") or "  " in text:
        element.set(qn("xml:space"), "preserve")


def _locator(value: Any) -> SourceLocator:
    if not isinstance(value, SourceLocator):
        raise ValueError("Refinement OOXML operations require SourceLocator")
    return value
