from __future__ import annotations

from copy import deepcopy
import re
from typing import Any, Dict

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from document_engine.refinement.contracts import TextSpan
from document_engine.renderer.source_locator import ResolvedRunSpan, SourceLocator
from document_engine.utils.errors import SourceReferenceError
from document_engine.utils.wml_text import visible_token as shared_visible_token

from .base import execute_safely, first_source_ref


class FieldOperationHandler:
    capabilities = frozenset({"field.seq", "field.ref", "field.pageref", "field.visibility", "run_span.replace"})
    composable = False

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            locator = _locator(locator_or_indexes)
            value = dict(operation.get("value") or {})
            if operation.get("operation") == "field.hide_legacy_control":
                paragraph = locator.resolve(
                    first_source_ref(operation), expected_kind="paragraph", verify_fingerprint=False,
                )
                instruction = " ".join(str(value.get("instruction", "")).split())
                if not re.match(r"^MACROBUTTON\s+MTEditEquationSection2\b", instruction, re.IGNORECASE):
                    raise ValueError("Legacy MathType control hiding requires an exact MTEditEquationSection2 instruction")
                details = _hide_complex_field_runs(paragraph._p, instruction)
                return details, {
                    "field_delta": {},
                    "layout_changed": details["changed_run_count"] > 0,
                    "field_instruction_changed": False,
                }, [{"kind": "field_visibility", **details}]
            components = [dict(item) for item in value.get("components", [])]
            instruction = " ".join(str(value.get("instruction", "")).split())
            if not instruction and not components:
                raise ValueError("Field operation requires an instruction")
            span = _span(operation)
            resolved = locator.resolve_run_span(first_source_ref(operation), span)
            expected_text = str(operation.get("preconditions", {}).get("expected_text", ""))
            if components:
                bookmark_name = str(value.get("bookmark_name", ""))
                if not bookmark_name:
                    raise ValueError("Caption field group requires a bookmark name")
                instructions = [" ".join(str(item["instruction"]).split()) for item in components if item.get("instruction")]
                if _caption_field_group_exists(resolved.paragraph._p, span, bookmark_name, instructions):
                    return {"status": "reused", "bookmark_name": bookmark_name}, {"field_delta": {}, "bookmark_delta": 0}, [{"kind": "caption_field", "status": "reused", "bookmark_name": bookmark_name}]
                if resolved.risk_flags:
                    raise SourceReferenceError(
                        "Field replacement overlaps protected run structures.",
                        details={"operation_id": operation.get("operation_id"), "risk_flags": list(resolved.risk_flags)},
                    )
                if expected_text and resolved.visible_text[span.start:span.end] != expected_text:
                    raise SourceReferenceError("Field span text precondition changed.", details={"operation_id": operation.get("operation_id")})
                if locator.resolve_bookmark(bookmark_name):
                    raise SourceReferenceError(
                        "Caption bookmark exists outside the requested number span.",
                        details={"bookmark_name": bookmark_name, "operation_id": operation.get("operation_id")},
                    )
                bookmark_id = _next_bookmark_id(locator)
                details = _replace_with_field_group(resolved, components, bookmark_name, bookmark_id)
                field_delta: dict[str, int] = {}
                for item in components:
                    if item.get("instruction"):
                        field_type = str(item["instruction"]).split(" ", 1)[0].upper()
                        field_delta[field_type] = field_delta.get(field_type, 0) + 1
                return details, {
                    "field_delta": field_delta, "bookmark_delta": 1,
                    "visible_field_result_change_allowed": True,
                }, [{"kind": "caption_field", "status": "written", "bookmark_name": bookmark_name, "bookmark_id": bookmark_id}]
            if _field_exists_at_span(resolved.paragraph._p, span, instruction):
                return {
                    "status": "reused", "instruction": instruction,
                    "source_id": str(operation.get("source_id", "")), "text_span": span.to_dict(),
                }, {"field_delta": {}}, [{
                    "kind": "field", "status": "reused", "instruction": instruction,
                    "source_id": str(operation.get("source_id", "")), "text_span": span.to_dict(),
                }]
            if resolved.risk_flags:
                raise SourceReferenceError(
                    "Field replacement overlaps protected run structures.",
                    details={"operation_id": operation.get("operation_id"), "risk_flags": list(resolved.risk_flags)},
                )
            if expected_text and resolved.visible_text[span.start:span.end] != expected_text:
                raise SourceReferenceError("Field span text precondition changed.", details={"operation_id": operation.get("operation_id")})
            details = _replace_with_field(
                resolved,
                instruction,
                str(value.get("cached_result", "")),
            )
            field_type = instruction.split(" ", 1)[0].upper()
            return details, {"field_delta": {field_type: 1}, "visible_field_result_change_allowed": True}, [{"kind": "field", "status": "written", "instruction": instruction}]

        return execute_safely(operation, run)


def _hide_complex_field_runs(paragraph: Any, requested_instruction: str) -> Dict[str, Any]:
    runs = [node for node in paragraph.iter() if etree.QName(node).localname == "r"]
    depth = 0
    start: int | None = None
    instruction_parts: list[str] = []
    instruction_entries: list[tuple[Any, str]] = []
    matching_fields = 0
    changed_runs = 0
    for index, run in enumerate(runs):
        for node in run.iter():
            local_name = etree.QName(node).localname
            if local_name == "fldChar":
                field_char_type = node.get(qn("w:fldCharType"))
                if field_char_type == "begin":
                    if depth == 0:
                        start = index
                        instruction_parts = []
                        instruction_entries = []
                    depth += 1
                elif field_char_type == "end":
                    if depth <= 0:
                        raise SourceReferenceError("The legacy MathType control field has invalid nesting")
                    depth -= 1
                    if depth == 0 and start is not None:
                        instruction = " ".join("".join(instruction_parts).split())
                        if instruction == requested_instruction:
                            matching_fields += 1
                            for argument_run in _legacy_mathtype_argument_runs(instruction_entries):
                                changed_runs += _set_run_hidden(argument_run)
                        start = None
                        instruction_parts = []
                        instruction_entries = []
            elif local_name == "instrText" and depth == 1 and start is not None:
                text = str(node.text or "")
                instruction_parts.append(text)
                instruction_entries.append((run, text))
    if depth != 0:
        raise SourceReferenceError("The legacy MathType control field is not structurally closed")
    if matching_fields == 0:
        raise SourceReferenceError(
            "The exact legacy MathType control field was not found at its source paragraph",
            details={"instruction": requested_instruction},
        )
    return {
        "status": "written" if changed_runs else "reused",
        "matching_field_count": matching_fields,
        "changed_run_count": changed_runs,
        "instruction_preserved": True,
        "nested_fields_preserved": True,
    }


def _legacy_mathtype_argument_runs(entries: list[tuple[Any, str]]) -> list[Any]:
    raw_instruction = "".join(text for _, text in entries)
    match = re.match(r"^\s*MACROBUTTON\s+MTEditEquationSection2(?:\s+|$)", raw_instruction, re.IGNORECASE)
    if match is None:
        raise SourceReferenceError("The legacy MathType control instruction is not structurally recognizable")
    boundary = match.end()
    cursor = 0
    first_argument_entry = len(entries)
    for entry_index, (_, text) in enumerate(entries):
        cursor += len(text)
        if cursor < boundary:
            continue
        if raw_instruction[boundary:cursor].strip():
            raise SourceReferenceError(
                "The legacy MathType command and visible arguments share one instruction run",
                details={"reason": "unsafe_instruction_run_boundary"},
            )
        first_argument_entry = entry_index + 1
        break
    argument_runs = list(dict.fromkeys(run for run, _ in entries[first_argument_entry:]))
    if not argument_runs:
        raise SourceReferenceError("The legacy MathType control has no independently hideable argument runs")
    return argument_runs


def _set_run_hidden(run: Any) -> int:
    rpr = next((child for child in run if etree.QName(child).localname == "rPr"), None)
    if rpr is None:
        rpr = OxmlElement("w:rPr")
        run.insert(0, rpr)
    vanish = next((child for child in rpr if etree.QName(child).localname == "vanish"), None)
    if vanish is None:
        vanish = OxmlElement("w:vanish")
        rpr.append(vanish)
        return 1
    current = str(vanish.get(qn("w:val"), "1")).casefold()
    if current in {"0", "false", "off", "no"}:
        vanish.set(qn("w:val"), "1")
        return 1
    return 0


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
            anchor = locator.resolve(first_source_ref(operation), expected_kind="paragraph", verify_fingerprint=False)
            target = anchor._p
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
            body = target.getparent()
            position = str(value.get("position", operation.get("anchor", "after")))
            insert_at = body.index(target) + (1 if position == "after" else 0)
            generated: list[Any] = []
            if bool(value.get("create_heading", False)):
                heading = OxmlElement("w:p")
                heading.set(qn("w:rsidR"), "F0F0F0F5")
                ppr = OxmlElement("w:pPr")
                binding = dict(value.get("style_binding") or {})
                style_id = str(binding.get("style_id", ""))
                if not style_id:
                    raise ValueError("Generated TOC heading requires an exact style binding")
                pstyle = OxmlElement("w:pStyle")
                pstyle.set(qn("w:val"), style_id)
                ppr.append(pstyle)
                keep_next = OxmlElement("w:keepNext")
                ppr.append(keep_next)
                if bool(value.get("page_break_before", True)):
                    page_break = OxmlElement("w:pageBreakBefore")
                    ppr.append(page_break)
                heading.append(ppr)
                run = OxmlElement("w:r")
                text = OxmlElement("w:t")
                text.text = str(value.get("heading_text", "目录"))
                run.append(text)
                heading.append(run)
                body.insert(insert_at, heading)
                generated.append(heading)
                insert_at += 1
            body.insert(insert_at, paragraph)
            generated.append(paragraph)
            locator.register_generated("generated:toc", tuple(generated))
            paragraph_delta = len(generated)
            return {"status": "written", "position": position, "heading_created": paragraph_delta == 2}, {"field_delta": {"TOC": 1}, "paragraph_delta": paragraph_delta}, [{"kind": "toc", "status": "written", "heading_created": paragraph_delta == 2}]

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


def _replace_with_field_group(
    resolved: ResolvedRunSpan, components: list[dict[str, Any]], bookmark_name: str, bookmark_id: int,
) -> Dict[str, Any]:
    selected = list(resolved.nodes)
    if not selected or resolved.span.length == 0:
        raise SourceReferenceError("Caption field replacement requires a non-empty text span")
    first, last = selected[0], selected[-1]
    first_run, last_run = first.run, last.run
    if first_run is None or last_run is None:
        raise SourceReferenceError("Caption field span is not contained by normal runs")
    rpr = next((deepcopy(child) for child in first_run if etree.QName(child).localname == "rPr"), None)
    bookmark_start = OxmlElement("w:bookmarkStart")
    bookmark_start.set(qn("w:id"), str(bookmark_id))
    bookmark_start.set(qn("w:name"), bookmark_name)
    bookmark_end = OxmlElement("w:bookmarkEnd")
    bookmark_end.set(qn("w:id"), str(bookmark_id))
    inserted: list[Any] = [bookmark_start]
    for component in components:
        if component.get("instruction"):
            inserted.extend(_field_runs(str(component["instruction"]), str(component.get("cached_result", "")), rpr))
        elif "text" in component:
            run = _run_with_rpr(rpr)
            text = OxmlElement("w:t")
            text.text = str(component.get("text", ""))
            _preserve_space(text)
            run.append(text)
            inserted.append(run)
    inserted.append(bookmark_end)
    same_run = first_run is last_run
    if same_run:
        run_nodes = [item for item in _paragraph_text_nodes(resolved) if item.run is first_run]
        run_start = min(item.start for item in run_nodes)
        run_end = max(item.end for item in run_nodes)
        prefix = resolved.visible_text[run_start:resolved.span.start]
        suffix = resolved.visible_text[resolved.span.end:run_end]
        for item in run_nodes:
            item.element.text = ""
        run_nodes[0].element.text = prefix
        _preserve_space(run_nodes[0].element)
    else:
        suffix = last.text[resolved.span.end - last.start:]
        first.element.text = first.text[:resolved.span.start - first.start]
        last.element.text = suffix
        _preserve_space(first.element)
        _preserve_space(last.element)
        for item in selected[1:-1]:
            item.element.text = ""
    cursor = first_run
    for element in inserted:
        cursor.addnext(element)
        cursor = element
    if same_run and suffix:
        suffix_run = _run_with_rpr(rpr)
        suffix_text = OxmlElement("w:t")
        suffix_text.text = suffix
        _preserve_space(suffix_text)
        suffix_run.append(suffix_text)
        cursor.addnext(suffix_run)
    return {
        "status": "written", "bookmark_name": bookmark_name, "bookmark_id": bookmark_id,
        "field_count": sum(1 for item in components if item.get("instruction")),
    }


def _caption_field_group_exists(
    paragraph: Any, span: TextSpan, bookmark_name: str, instructions: list[str],
) -> bool:
    position = 0
    bookmark_start: int | None = None
    fields: list[tuple[int, int, str]] = []
    stack: list[dict[str, Any]] = []
    for element in paragraph.iter():
        local = etree.QName(element).localname
        if local == "bookmarkStart" and str(element.get(qn("w:name"), "")) == bookmark_name:
            bookmark_start = position
        elif local == "bookmarkEnd" and bookmark_start is not None:
            bookmark_id = str(element.get(qn("w:id"), ""))
            matching_start = next((node for node in paragraph.iter() if etree.QName(node).localname == "bookmarkStart" and str(node.get(qn("w:name"), "")) == bookmark_name), None)
            if matching_start is not None and str(matching_start.get(qn("w:id"), "")) == bookmark_id:
                normalized = [value for start, end, value in fields if bookmark_start <= start and end <= position]
                return bookmark_start == span.start and position == span.end and normalized == instructions
        if local == "fldChar":
            kind = str(element.get(qn("w:fldCharType"), "")).casefold()
            if kind == "begin":
                stack.append({"instruction": [], "result_start": None})
            elif kind == "separate" and stack:
                stack[-1]["result_start"] = position
            elif kind == "end" and stack:
                frame = stack.pop()
                if frame["result_start"] is not None:
                    fields.append((int(frame["result_start"]), position, " ".join("".join(frame["instruction"]).split())))
            continue
        if local == "instrText" and stack:
            stack[-1]["instruction"].append(element.text or "")
            continue
        token = _visible_token(element)
        if token is not None:
            position += len(token)
    return False


def _next_bookmark_id(locator: SourceLocator) -> int:
    used = {
        int(value)
        for element in locator.document._element.iter()
        if etree.QName(element).localname == "bookmarkStart"
        for key, value in element.attrib.items()
        if etree.QName(key).localname == "id" and str(value).isdigit()
    }
    value = 0
    while value in used:
        value += 1
    return value


def _field_exists_at_span(paragraph: Any, span: TextSpan, instruction: str) -> bool:
    """Match an idempotent complex field only at the requested visible span."""

    position = 0
    stack: list[dict[str, Any]] = []
    requested_instruction = " ".join(instruction.split())
    for element in paragraph.iter():
        local = etree.QName(element).localname
        if local == "fldChar":
            kind = str(element.get(qn("w:fldCharType"), "")).casefold()
            if kind == "begin":
                stack.append({"instruction": [], "result_start": None})
            elif kind == "separate" and stack:
                stack[-1]["result_start"] = position
            elif kind == "end" and stack:
                frame = stack.pop()
                normalized = " ".join("".join(frame["instruction"]).split())
                if frame["result_start"] == span.start and position == span.end and normalized == requested_instruction:
                    return True
            continue
        if local == "instrText" and stack:
            stack[-1]["instruction"].append(element.text or "")
            continue
        token = _visible_token(element)
        if token is not None:
            position += len(token)
    return False


def _visible_token(element: Any) -> str | None:
    return shared_visible_token(element)


def _run_with_rpr(rpr: Any) -> Any:
    run = OxmlElement("w:r")
    if rpr is not None:
        run.append(deepcopy(rpr))
    return run


def _paragraph_text_nodes(resolved: ResolvedRunSpan):
    locator_nodes = []
    position = 0
    for node in resolved.paragraph._p.iter():
        text = _visible_token(node)
        if text is None:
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
