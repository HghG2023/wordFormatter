from __future__ import annotations

from pathlib import Path
from dataclasses import dataclass
from typing import Any, Dict

from docx import Document
from lxml import etree

from document_engine.contracts.source_reference import SourceReference, parse_source_ref, source_id_of
from document_engine.input.docx_block_stream import DocxBlock, iter_docx_blocks
from document_engine.utils.errors import SourceReferenceError
from document_engine.utils.wml_text import visible_token as shared_visible_token
from document_engine.refinement.contracts import TextSpan


@dataclass(frozen=True)
class ResolvedTextNode:
    element: Any
    run: Any
    start: int
    end: int
    text: str
    risk_flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class ResolvedRunSpan:
    paragraph: Any
    span: TextSpan
    visible_text: str
    nodes: tuple[ResolvedTextNode, ...]
    risk_flags: tuple[str, ...] = ()


class SourceLocator:
    """Resolve structured source refs back to exact in-place DOCX objects."""

    def __init__(self, path_or_document: str | Path | Any) -> None:
        self.document = path_or_document if hasattr(path_or_document, "_element") else Document(str(path_or_document))
        self.generated: Dict[str, Any] = {}
        self._generation = 0
        self.refresh()

    def refresh(self) -> None:
        self.blocks = {block.source_ref.source_id: block for block in iter_docx_blocks(self.document)}
        self.legacy = {block.source_ref.legacy_ref: block for block in self.blocks.values()}
        self._generation += 1

    def invalidate(self) -> None:
        self.refresh()

    def resolve(self, source_ref: Any, *, expected_kind: str | None = None, verify_fingerprint: bool = True) -> Any:
        """Resolve and verify source identity; never silently choose another object."""

        parsed = parse_source_ref(source_ref)
        if isinstance(parsed, SourceReference):
            block = self.blocks.get(parsed.source_id)
            if block is None:
                raise SourceReferenceError("Source id is not present in the target DOCX.", details={"source_id": parsed.source_id})
            actual = block.source_ref
            if parsed.part_name != actual.part_name or parsed.body_order != actual.body_order:
                raise SourceReferenceError("Source reference location changed.", details={"source_id": parsed.source_id})
            if expected_kind and actual.object_kind != expected_kind:
                raise SourceReferenceError(
                    "Source object kind does not match the operation precondition.",
                    details={"source_id": parsed.source_id, "expected": expected_kind, "actual": actual.object_kind},
                )
            if verify_fingerprint and parsed.fingerprint and parsed.fingerprint != actual.fingerprint:
                raise SourceReferenceError("Source object fingerprint changed.", details={"source_id": parsed.source_id})
        else:
            block = self.legacy.get(str(parsed))
            if block is None:
                raise SourceReferenceError("Legacy source reference is not present in the target DOCX.", details={"source_ref": str(parsed)})
        return block.table if block.table is not None else block.paragraph if block.paragraph is not None else block.element

    def source_id(self, source_ref: Any) -> str:
        return source_id_of(source_ref)

    def resolve_anchor_before(self, source_ref: Any) -> Any:
        target = self.resolve(source_ref, verify_fingerprint=False)
        return target._element if hasattr(target, "_element") else target

    def resolve_anchor_after(self, source_ref: Any) -> Any:
        return self.resolve_anchor_before(source_ref)

    def resolve_paragraph_target(self, source_ref: Any, table_address: Dict[str, int] | None = None) -> Any:
        if not table_address:
            return self.resolve(source_ref, expected_kind="paragraph", verify_fingerprint=False)
        table = self.resolve(source_ref, expected_kind="table", verify_fingerprint=False)
        row = int(table_address["row"])
        column = int(table_address["column"])
        paragraph_index = int(table_address.get("paragraph", 0))
        try:
            return table.rows[row].cells[column].paragraphs[paragraph_index]
        except (IndexError, KeyError) as exc:
            raise SourceReferenceError(
                "Table-cell paragraph address no longer resolves.",
                details={"source_id": source_id_of(source_ref), "table_address": dict(table_address)},
            ) from exc

    def resolve_run_span(
        self,
        source_ref: Any,
        span: TextSpan | Dict[str, int],
        *,
        table_address: Dict[str, int] | None = None,
    ) -> ResolvedRunSpan:
        requested = span if isinstance(span, TextSpan) else TextSpan(int(span["start"]), int(span["end"]))
        paragraph = self.resolve_paragraph_target(source_ref, table_address)
        p = getattr(paragraph, "_p", None)
        if p is None:
            raise SourceReferenceError("Run span target is not a paragraph.", details={"source_id": source_id_of(source_ref)})
        values: list[ResolvedTextNode] = []
        visible: list[str] = []
        position = 0
        field_stack: list[dict[str, bool]] = []
        for node in p.iter():
            local = etree.QName(node).localname
            if local == "fldChar":
                kind = str(_attribute_local(node, "fldCharType") or "").casefold()
                if kind == "begin":
                    field_stack.append({"separate": False})
                elif kind == "separate" and field_stack:
                    field_stack[-1]["separate"] = True
                elif kind == "end" and field_stack:
                    field_stack.pop()
            token = _visible_token(node)
            if token is None:
                continue
            run = _ancestor(node, "r")
            risks = _risk_flags(node, run)
            if any(frame["separate"] for frame in field_stack) or any(
                etree.QName(ancestor).localname == "fldSimple" for ancestor in node.iterancestors()
            ):
                risks.add("field_result")
            risks = tuple(sorted(risks))
            values.append(ResolvedTextNode(node, run, position, position + len(token), token, risks))
            visible.append(token)
            position += len(token)
        text = "".join(visible)
        if requested.end > len(text):
            raise SourceReferenceError(
                "Run span is outside the current paragraph text.",
                details={"source_id": source_id_of(source_ref), "span": requested.to_dict(), "text_length": len(text)},
            )
        selected = tuple(item for item in values if item.end > item.start and item.start < requested.end and requested.start < item.end)
        if requested.length and not selected:
            raise SourceReferenceError("Run span has no resolvable text nodes.", details={"source_id": source_id_of(source_ref)})
        risks = tuple(sorted({flag for item in selected for flag in item.risk_flags}))
        return ResolvedRunSpan(paragraph, requested, text, selected, risks)

    def resolve_field(self, *, field_type: str | None = None, instruction_contains: str | None = None) -> list[Any]:
        matches = []
        instruction = ""
        begin = None
        for element in self.document._element.iter():
            local = etree.QName(element).localname
            if local == "fldSimple":
                value = _attribute_local(element, "instr") or ""
                if _field_matches(value, field_type, instruction_contains):
                    matches.append(element)
            elif local == "fldChar":
                kind = (_attribute_local(element, "fldCharType") or "").lower()
                if kind == "begin":
                    begin, instruction = element, ""
                elif kind == "end" and begin is not None:
                    if _field_matches(instruction, field_type, instruction_contains):
                        matches.append(begin)
                    begin, instruction = None, ""
            elif local == "instrText" and begin is not None:
                instruction += element.text or ""
        return matches

    def resolve_bookmark(self, name: str) -> tuple[Any, Any] | None:
        start = next((element for element in self.document._element.iter() if etree.QName(element).localname == "bookmarkStart" and _attribute_local(element, "name") == name), None)
        if start is None:
            return None
        bookmark_id = _attribute_local(start, "id")
        end = next((element for element in self.document._element.iter() if etree.QName(element).localname == "bookmarkEnd" and _attribute_local(element, "id") == bookmark_id), None)
        return (start, end) if end is not None else None

    def resolve_section_boundary(self, source_ref: Any) -> Any:
        target = self.resolve_anchor_after(source_ref)
        current = target
        while current is not None:
            if etree.QName(current).localname == "sectPr":
                return current
            current = current.getnext()
        body = self.document._element.body
        return next((child for child in reversed(list(body)) if etree.QName(child).localname == "sectPr"), None)

    def resolve_header_footer(self, section_index: int, kind: str = "footer") -> Any:
        if section_index < 0 or section_index >= len(self.document.sections):
            raise SourceReferenceError("Section index is out of range.", details={"section_index": section_index})
        section = self.document.sections[section_index]
        if kind == "header":
            return section.header
        if kind == "footer":
            return section.footer
        if kind == "first_page_header":
            return section.first_page_header
        if kind == "first_page_footer":
            return section.first_page_footer
        raise SourceReferenceError("Unsupported header/footer kind.", details={"kind": kind})

    def register_generated(self, object_id: str, value: Any) -> None:
        self.generated[object_id] = value

    def resolve_generated(self, object_id: str) -> Any:
        if object_id not in self.generated:
            raise SourceReferenceError("Generated object is not registered.", details={"object_id": object_id})
        return self.generated[object_id]


def _visible_token(element: Any) -> str | None:
    return shared_visible_token(element)


def _ancestor(element: Any, local_name: str) -> Any:
    current = element
    while current is not None:
        if etree.QName(current).localname == local_name:
            return current
        current = current.getparent()
    return None


def _risk_flags(element: Any, run: Any) -> set[str]:
    flags: set[str] = set()
    current = element.getparent()
    risky = {"hyperlink", "ins", "del", "moveFrom", "moveTo", "sdt", "smartTag"}
    while current is not None and etree.QName(current).localname != "p":
        local = etree.QName(current).localname
        if local in risky:
            flags.add(local)
        current = current.getparent()
    if run is not None:
        specials = {"drawing", "pict", "object", "fldChar", "instrText", "footnoteReference", "endnoteReference", "tab", "br", "cr"}
        flags.update(etree.QName(node).localname for node in run.iter() if etree.QName(node).localname in specials)
    return flags


def _attribute_local(element: Any, name: str) -> str | None:
    for key, value in element.attrib.items():
        if etree.QName(key).localname == name:
            return str(value)
    return None


def _field_matches(instruction: str, field_type: str | None, contains: str | None) -> bool:
    normalized = " ".join(instruction.split())
    actual = normalized.split(" ", 1)[0].upper() if normalized else ""
    return (field_type is None or actual == field_type.upper()) and (contains is None or contains in normalized)
