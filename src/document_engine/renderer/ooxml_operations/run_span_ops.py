from __future__ import annotations

from copy import deepcopy
import hashlib
from typing import Any, Dict

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from document_engine.refinement.contracts import TextSpan
from document_engine.refinement.micro_typography.segmentation.grapheme_segmenter import grapheme_boundaries
from document_engine.renderer.source_locator import ResolvedRunSpan, SourceLocator
from document_engine.utils.errors import SourceReferenceError

from .base import execute_safely, first_source_ref


class CharacterProfileOperationHandler:
    capabilities = frozenset({
        "micro_typography.character_profile", "run_span.split", "run.font_slots",
        "run.language", "east_asian.layout",
    })
    composable = True

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            locator = _locator(locator_or_indexes)
            span = _span(operation)
            value = dict(operation.get("value") or {})
            address = _table_address(value, operation)
            resolved = locator.resolve_run_span(first_source_ref(operation), span, table_address=address)
            expected = str(value.get("expected_text", ""))
            actual = resolved.visible_text[span.start:span.end]
            if expected and actual != expected:
                raise SourceReferenceError("Character-profile span text precondition changed.")
            if span.start not in grapheme_boundaries(resolved.visible_text) or span.end not in grapheme_boundaries(resolved.visible_text):
                raise SourceReferenceError("Character-profile span is not aligned to grapheme boundaries.")
            if resolved.risk_flags:
                raise SourceReferenceError("Character-profile span overlaps protected structures.", details={"risk_flags": list(resolved.risk_flags)})
            target_runs = _isolate_span_runs(resolved)
            changed_properties = 0
            for target in target_runs:
                changed_properties += _apply_properties(target, dict(value.get("properties", {})))
            return (
                {"status": "written" if changed_properties else "reused", "run_count": len(target_runs), "changed_property_count": changed_properties, "policy_hash": value.get("policy_hash")},
                {"literal_text_changed": False, "paragraph_delta": 0},
                [{"kind": "grapheme_span", "start": span.start, "end": span.end, "run_count": len(target_runs)}],
            )

        return execute_safely(operation, run)


class ExactTextSpanOperationHandler:
    capabilities = frozenset({"micro_typography.exact_replace", "run_span.split"})
    composable = True

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            locator = _locator(locator_or_indexes)
            span = _span(operation)
            value = dict(operation.get("value") or {})
            address = _table_address(value, operation)
            resolved = locator.resolve_run_span(first_source_ref(operation), span, table_address=address)
            replacement = str(value.get("text", ""))
            blocking_risks = set(resolved.risk_flags)
            if replacement in {"", " "}:
                blocking_risks -= {"tab", "br", "cr"}
            if blocking_risks:
                raise SourceReferenceError("Exact replacement overlaps protected structures.", details={"risk_flags": sorted(blocking_risks)})
            boundaries = grapheme_boundaries(resolved.visible_text)
            if span.start not in boundaries or span.end not in boundaries:
                raise SourceReferenceError("Exact replacement would split a grapheme cluster.")
            expected = str(value.get("expected_text", ""))
            actual = resolved.visible_text[span.start:span.end]
            if actual == replacement and actual != expected:
                return {"status": "reused", "text": actual}, {"literal_text_changed": False}, [{"kind": "exact_change", "status": "reused"}]
            if actual != expected or _sha(actual) != str(operation.get("preconditions", {}).get("expected_text_hash", _sha(actual))):
                raise SourceReferenceError("Exact replacement before-text/hash precondition changed.")
            replace_resolved_span(resolved, replacement)
            return (
                {"status": "written", "before": expected, "after": replacement},
                {"literal_text_changed": expected != replacement, "paragraph_delta": 0},
                [{"kind": "exact_change", "start": span.start, "end": span.end, "finding_id": value.get("finding_id")}],
            )

        return execute_safely(operation, run)


def _isolate_span_runs(resolved: ResolvedRunSpan) -> list[Any]:
    selected_runs: list[Any] = []
    seen: set[int] = set()
    for node in resolved.nodes:
        if node.run is not None and id(node.run) not in seen:
            seen.add(id(node.run))
            selected_runs.append(node.run)
    targets: list[Any] = []
    for run in selected_runs:
        entries = [item for item in _all_text_nodes(resolved.paragraph._p) if item[0] is run]
        run_start = min(item[1] for item in entries)
        run_end = max(item[2] for item in entries)
        local_start = max(0, resolved.span.start - run_start)
        local_end = min(run_end - run_start, resolved.span.end - run_start)
        if local_start == 0 and local_end == run_end - run_start:
            targets.append(run)
        else:
            targets.append(_split_plain_run(run, local_start, local_end))
    return targets


def _split_plain_run(run: Any, start: int, end: int) -> Any:
    allowed = {"rPr", "t"}
    actual = {etree.QName(child).localname for child in run}
    if not actual.issubset(allowed):
        raise SourceReferenceError("Partial span requires a plain text run.", details={"run_children": sorted(actual)})
    text = "".join(child.text or "" for child in run if etree.QName(child).localname == "t")
    if not (0 <= start < end <= len(text)):
        raise SourceReferenceError("Partial run split range is invalid.")
    rpr = next((child for child in run if etree.QName(child).localname == "rPr"), None)
    pieces = [text[:start], text[start:end], text[end:]]
    clones = [_text_run(piece, rpr, run) for piece in pieces if piece]
    selected_index = 0 if start == 0 else 1
    parent = run.getparent()
    position = parent.index(run)
    parent.remove(run)
    for offset, clone in enumerate(clones):
        parent.insert(position + offset, clone)
    return clones[selected_index]


def _text_run(text: str, rpr: Any, original: Any) -> Any:
    run = OxmlElement("w:r")
    for key, value in original.attrib.items():
        run.set(key, value)
    if rpr is not None:
        run.append(deepcopy(rpr))
    node = OxmlElement("w:t")
    node.text = text
    if text.startswith(" ") or text.endswith(" ") or "  " in text:
        node.set(qn("xml:space"), "preserve")
    run.append(node)
    return run


def _apply_properties(run: Any, properties: dict[str, Any]) -> int:
    rpr = next((child for child in run if etree.QName(child).localname == "rPr"), None)
    if rpr is None:
        rpr = OxmlElement("w:rPr")
        run.insert(0, rpr)
    changed = 0
    font_values = {key.split(".", 1)[1]: value for key, value in properties.items() if key.startswith("font.") and key != "font.size_pt"}
    if font_values:
        fonts = _child(rpr, "rFonts")
        for slot, value in font_values.items():
            changed += _set_attr(fonts, slot, value)
    lang_values = {key.split(".", 1)[1]: value for key, value in properties.items() if key.startswith("lang.")}
    if lang_values:
        lang = _child(rpr, "lang")
        for slot, value in lang_values.items():
            changed += _set_attr(lang, slot, value)
    if "font.size_pt" in properties:
        half_points = str(round(float(properties["font.size_pt"]) * 2))
        changed += _set_attr(_child(rpr, "sz"), "val", half_points)
        changed += _set_attr(_child(rpr, "szCs"), "val", half_points)
    for key, local in (("font.bold", "b"), ("font.italic", "i")):
        if key in properties:
            element = _child(rpr, local)
            changed += _set_attr(element, "val", "1" if properties[key] else "0")
    if "spacing.pt" in properties:
        changed += _set_attr(_child(rpr, "spacing"), "val", str(round(float(properties["spacing.pt"]) * 20)))
    if "scale.percent" in properties:
        changed += _set_attr(_child(rpr, "w"), "val", str(int(properties["scale.percent"])))
    if "layout.east_asian" in properties and isinstance(properties["layout.east_asian"], dict):
        layout = _child(rpr, "eastAsianLayout")
        for key, value in properties["layout.east_asian"].items():
            changed += _set_attr(layout, str(key), value)
    return changed


def replace_resolved_span(resolved: ResolvedRunSpan, replacement: str) -> None:
    selected = list(resolved.nodes)
    if not selected or resolved.span.length == 0:
        raise SourceReferenceError("Exact replacement requires a non-empty resolvable span.")
    non_text = [item for item in selected if etree.QName(item.element).localname != "t"]
    if non_text:
        for item in selected:
            if resolved.span.start > item.start or resolved.span.end < item.end:
                raise SourceReferenceError("Structural whitespace replacement must cover complete nodes.")
        if any(etree.QName(item.element).localname not in {"tab", "br", "cr"} for item in selected):
            raise SourceReferenceError("Only tabs and manual line breaks may be normalized as structural whitespace.")
        first_parent = selected[0].element.getparent()
        first_position = first_parent.index(selected[0].element) if first_parent is not None else -1
        for item in selected:
            parent = item.element.getparent()
            if parent is not None:
                parent.remove(item.element)
        if replacement:
            if first_parent is None:
                raise SourceReferenceError("Structural whitespace replacement lost its parent run.")
            node = OxmlElement("w:t")
            node.text = replacement
            _preserve(node)
            first_parent.insert(first_position, node)
        return
    first, last = selected[0], selected[-1]
    if first.element is last.element:
        prefix = first.text[:resolved.span.start - first.start]
        suffix = first.text[resolved.span.end - first.start:]
        first.element.text = prefix + replacement + suffix
        _preserve(first.element)
        return
    first.element.text = first.text[:resolved.span.start - first.start] + replacement
    last.element.text = last.text[resolved.span.end - last.start:]
    _preserve(first.element)
    _preserve(last.element)
    for item in selected[1:-1]:
        item.element.text = ""


def _all_text_nodes(paragraph: Any) -> list[tuple[Any, int, int]]:
    result = []
    position = 0
    for node in paragraph.iter():
        local = etree.QName(node).localname
        value = (
            node.text or "" if local == "t" else
            "\t" if local == "tab" else
            "\n" if local in {"br", "cr"} else
            "‑" if local == "noBreakHyphen" else
            "\u00ad" if local == "softHyphen" else
            None
        )
        if value is None:
            continue
        run = node
        while run is not None and etree.QName(run).localname != "r":
            run = run.getparent()
        result.append((run, position, position + len(value)))
        position += len(value)
    return result


def _child(parent: Any, local: str) -> Any:
    existing = next((item for item in parent if etree.QName(item).localname == local), None)
    if existing is not None:
        return existing
    value = OxmlElement(f"w:{local}")
    parent.append(value)
    return value


def _set_attr(element: Any, name: str, value: Any) -> int:
    key = qn(f"w:{name}")
    requested = str(value)
    if element.get(key) == requested:
        return 0
    element.set(key, requested)
    return 1


def _preserve(element: Any) -> None:
    value = element.text or ""
    if value.startswith(" ") or value.endswith(" ") or "  " in value:
        element.set(qn("xml:space"), "preserve")


def _span(operation: Dict[str, Any]) -> TextSpan:
    value = operation.get("text_span")
    if not isinstance(value, dict):
        raise ValueError("Micro-typography span operation requires text_span.")
    return TextSpan(int(value["start"]), int(value["end"]))


def _table_address(value: dict[str, Any], operation: dict[str, Any]) -> dict[str, int] | None:
    address = value.get("table_address") or operation.get("preconditions", {}).get("table_address")
    return {str(key): int(item) for key, item in address.items()} if isinstance(address, dict) else None


def _sha(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def _locator(value: Any) -> SourceLocator:
    if not isinstance(value, SourceLocator):
        raise ValueError("Micro-typography operations require SourceLocator.")
    return value
