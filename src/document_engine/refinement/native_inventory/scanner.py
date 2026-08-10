from __future__ import annotations

import hashlib
import platform
import re
import sys
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from lxml import etree

from document_engine import __version__
from document_engine.input.package_inventory import inspect_docx_package
from document_engine.refinement.contracts import (
    BookmarkInstance,
    FieldInstance,
    NativeWordInventory,
    NodeSlice,
    ParagraphTextMap,
    RunSlice,
    TextSpan,
)
from document_engine.utils.hashing import text_hash


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = f"{{{W_NS}}}"
FIELD_TYPES = {
    "TOC", "SEQ", "REF", "PAGEREF", "STYLEREF", "PAGE", "NUMPAGES", "SECTIONPAGES",
    "DOCPROPERTY", "DOCVARIABLE",
}
_SPACE = re.compile(r"\s+")
_PART_PATTERN = re.compile(r"^word/(?:document|settings|header\d+|footer\d+|footnotes|endnotes|comments)\.xml$")
_RISK_TAGS = {
    "hyperlink": "hyperlink",
    "ins": "revision",
    "del": "revision",
    "moveFrom": "revision",
    "moveTo": "revision",
    "sdt": "content_control",
    "drawing": "drawing",
    "pict": "legacy_drawing",
    "object": "ole_object",
    "txbxContent": "text_box",
    "commentRangeStart": "comment_range",
    "commentRangeEnd": "comment_range",
}
_SPECIAL_RUN_TAGS = {
    "tab", "br", "cr", "drawing", "pict", "object", "footnoteReference", "endnoteReference",
    "fldChar", "instrText", "sym", "separator", "continuationSeparator",
}


@dataclass
class _FieldFrame:
    field_id: str
    part_name: str
    depth: int
    begin_index: int
    instruction_parts: list[str] = field(default_factory=list)
    result_parts: list[str] = field(default_factory=list)
    separate_index: int | None = None
    in_result: bool = False
    risk_flags: list[str] = field(default_factory=list)
    source_id: str = ""


def build_native_word_inventory(
    path: str | Path,
    *,
    source_sha256: str = "",
    tree_hash: str = "",
    template_hash: str = "",
    config_hash: str = "",
    template_version: str = "",
    scan_headers_footers: bool = True,
    scan_footnotes_endnotes: bool = True,
) -> NativeWordInventory:
    """Scan Word-native facts once without exposing full body text in the sidecar."""

    source = Path(path)
    package = inspect_docx_package(source)
    inventory = NativeWordInventory(
        source_sha256=source_sha256 or str(package["source_sha256"]),
        tree_hash=tree_hash,
        template_hash=template_hash,
        config_hash=config_hash,
        tool_version=__version__,
        template_version=template_version,
        execution_environment={
            "platform": platform.system(),
            "platform_release": platform.release(),
            "python": platform.python_version(),
            "implementation": sys.implementation.name,
        },
    )
    counts: dict[str, int] = {
        "parts": 0, "paragraphs": 0, "tables": 0, "drawings": 0, "images": 0, "omml": 0,
        "sections": 0, "content_controls": 0, "hyperlinks": 0, "revisions": 0, "fields": 0,
        "bookmarks": 0, "comments": 0, "footnotes": 0, "endnotes": 0,
    }
    with zipfile.ZipFile(source) as archive:
        names = set(archive.namelist())
        inventory.macro_enabled = any(name.endswith("vbaProject.bin") for name in names)
        inventory.signed_document = any(name.startswith("_xmlsignatures/") for name in names)
        for part_name in sorted(names):
            if not _PART_PATTERN.match(part_name):
                continue
            if not scan_headers_footers and ("/header" in part_name or "/footer" in part_name):
                continue
            if not scan_footnotes_endnotes and part_name in {"word/footnotes.xml", "word/endnotes.xml"}:
                continue
            root = _parse_xml(archive.read(part_name), part_name)
            counts["parts"] += 1
            part_entry = _part_inventory(part_name, root)
            inventory.parts.append(part_entry)
            for key, value in part_entry["counts"].items():
                counts[key] = counts.get(key, 0) + int(value)
            paragraph_source_ids = _paragraph_source_id_map(root, part_name)
            fields, field_risks = _scan_fields(root, part_name, paragraph_source_ids)
            bookmarks, bookmark_risks = _scan_bookmarks(root, part_name, paragraph_source_ids)
            paragraph_maps, paragraph_risks = _scan_paragraphs(root, part_name, paragraph_source_ids)
            inventory.fields.extend(fields)
            inventory.bookmarks.extend(bookmarks)
            inventory.paragraph_maps.extend(paragraph_maps)
            inventory.high_risk_structures.extend(field_risks + bookmark_risks + paragraph_risks)
            if part_name == "word/settings.xml":
                protection = root.find(f".//{W}documentProtection")
                inventory.protected_document = protection is not None and _protection_enforced(protection)
                if inventory.protected_document:
                    inventory.high_risk_structures.append({
                        "part_name": part_name,
                        "node_index": _node_index(root, protection),
                        "code": "document_protected",
                        "blocking": True,
                        "edit": _attribute_local(protection, "edit") or "",
                    })
        inventoried_names = {item["part_name"] for item in inventory.parts}
        for item in package.get("parts", []):
            if item["part_name"] not in inventoried_names:
                inventory.parts.append({
                    "part_name": item["part_name"],
                    "size": item["size"],
                    "compressed_size": item["compressed_size"],
                    "sha256": item["sha256"],
                    "counts": {},
                })
    if inventory.macro_enabled:
        inventory.high_risk_structures.append({"part_name": "word/vbaProject.bin", "node_index": -1, "code": "macro_enabled_package", "blocking": True})
    if inventory.signed_document:
        inventory.high_risk_structures.append({"part_name": "_xmlsignatures", "node_index": -1, "code": "digitally_signed_package", "blocking": True})
    counts["parts"] = int(package.get("package_part_count", counts["parts"]))
    counts["fields"] = len(inventory.fields)
    counts["bookmarks"] = len(inventory.bookmarks)
    inventory.fields.sort(key=lambda item: item.field_id)
    inventory.bookmarks.sort(key=lambda item: (item.part_name, item.start_index, item.name))
    inventory.counts = counts
    return inventory


def normalize_field_instruction(value: str) -> str:
    """Normalize field whitespace while retaining switches and quoted values."""

    normalized = unicodedata.normalize("NFKC", value or "").replace("\u00a0", " ")
    return _SPACE.sub(" ", normalized).strip()


def field_type_of(instruction: str) -> str:
    match = re.match(r"\s*([A-Za-z]+)", instruction or "")
    value = match.group(1).upper() if match else "UNKNOWN"
    return value if value in FIELD_TYPES else value


def _parse_xml(payload: bytes, part_name: str) -> etree._Element:
    try:
        return etree.fromstring(payload, parser=etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False))
    except etree.XMLSyntaxError as exc:
        raise ValueError(f"Invalid XML part: {part_name}") from exc


def _part_inventory(part_name: str, root: etree._Element) -> dict[str, Any]:
    locals_ = [etree.QName(element).localname for element in root.iter()]
    revisions = sum(locals_.count(name) for name in ("ins", "del", "moveFrom", "moveTo"))
    counts = {
        "paragraphs": locals_.count("p"),
        "tables": locals_.count("tbl"),
        "drawings": locals_.count("drawing") + locals_.count("pict"),
        "images": locals_.count("blip") + locals_.count("imagedata"),
        "omml": locals_.count("oMath") + locals_.count("oMathPara"),
        "sections": locals_.count("sectPr"),
        "content_controls": locals_.count("sdt"),
        "hyperlinks": locals_.count("hyperlink"),
        "revisions": revisions,
        "comments": locals_.count("commentReference"),
        "footnotes": locals_.count("footnote"),
        "endnotes": locals_.count("endnote"),
        "page_numbering": locals_.count("pgNumType"),
    }
    return {
        "part_name": part_name,
        "root_tag": etree.QName(root).localname,
        "sha256": f"sha256:{hashlib.sha256(etree.tostring(root)).hexdigest()}",
        "counts": counts,
    }


def _scan_fields(root: etree._Element, part_name: str, source_ids: dict[str, str]) -> tuple[list[FieldInstance], list[dict[str, Any]]]:
    fields: list[FieldInstance] = []
    risks: list[dict[str, Any]] = []
    stack: list[_FieldFrame] = []
    field_counter = 0
    for node_index, element in enumerate(root.iter()):
        local = etree.QName(element).localname
        if local == "fldSimple":
            field_counter += 1
            instruction = normalize_field_instruction(_attribute_local(element, "instr") or "")
            result = "".join(_visible_tokens(element, include_field_instructions=False))
            broken = not bool(instruction)
            fields.append(FieldInstance(
                field_id=f"field:{part_name}:{field_counter:06d}",
                part_name=part_name,
                field_type=field_type_of(instruction),
                instruction=instruction,
                normalized_instruction=instruction,
                depth=len(stack),
                begin_index=node_index,
                separate_index=node_index,
                end_index=node_index,
                result_text_hash=text_hash(result),
                simple=True,
                broken=broken,
                risk_flags=["missing_instruction"] if broken else [],
                source_id=_source_id_for_element(root, element, part_name, source_ids),
            ))
            if broken:
                risks.append({"part_name": part_name, "node_index": node_index, "code": "simple_field_missing_instruction", "blocking": False})
            continue
        if local == "fldChar":
            kind = (_attribute_local(element, "fldCharType") or "").lower()
            if kind == "begin":
                field_counter += 1
                stack.append(_FieldFrame(
                    field_id=f"field:{part_name}:{field_counter:06d}",
                    part_name=part_name,
                    depth=len(stack),
                    begin_index=node_index,
                    source_id=_source_id_for_element(root, element, part_name, source_ids),
                ))
            elif kind == "separate":
                if not stack:
                    risks.append({"part_name": part_name, "node_index": node_index, "code": "field_separate_without_begin", "blocking": True})
                else:
                    frame = stack[-1]
                    if frame.separate_index is not None:
                        frame.risk_flags.append("duplicate_separate")
                    frame.separate_index = node_index
                    frame.in_result = True
            elif kind == "end":
                if not stack:
                    risks.append({"part_name": part_name, "node_index": node_index, "code": "field_end_without_begin", "blocking": True})
                else:
                    frame = stack.pop()
                    instruction = normalize_field_instruction("".join(frame.instruction_parts))
                    broken = not instruction or frame.separate_index is None or bool(frame.risk_flags)
                    flags = list(frame.risk_flags)
                    if not instruction:
                        flags.append("missing_instruction")
                    if frame.separate_index is None:
                        flags.append("missing_separate")
                    fields.append(FieldInstance(
                        field_id=frame.field_id,
                        part_name=part_name,
                        field_type=field_type_of(instruction),
                        instruction=instruction,
                        normalized_instruction=instruction,
                        depth=frame.depth,
                        begin_index=frame.begin_index,
                        separate_index=frame.separate_index,
                        end_index=node_index,
                        result_text_hash=text_hash("".join(frame.result_parts)),
                        simple=False,
                        broken=broken,
                        risk_flags=sorted(set(flags)),
                        source_id=frame.source_id,
                    ))
                    if broken:
                        risks.append({
                            "part_name": part_name,
                            "node_index": frame.begin_index,
                            "code": "broken_complex_field",
                            "field_id": frame.field_id,
                            "risk_flags": sorted(set(flags)),
                            "blocking": True,
                        })
            elif kind:
                risks.append({"part_name": part_name, "node_index": node_index, "code": "unknown_field_char_type", "value": kind, "blocking": True})
        elif local == "instrText" and stack:
            stack[-1].instruction_parts.append(element.text or "")
        elif local == "t" and stack and stack[-1].in_result:
            stack[-1].result_parts.append(element.text or "")
    while stack:
        frame = stack.pop()
        instruction = normalize_field_instruction("".join(frame.instruction_parts))
        flags = sorted(set(frame.risk_flags + ["missing_end"] + ([] if instruction else ["missing_instruction"])))
        fields.append(FieldInstance(
            field_id=frame.field_id,
            part_name=part_name,
            field_type=field_type_of(instruction),
            instruction=instruction,
            normalized_instruction=instruction,
            depth=frame.depth,
            begin_index=frame.begin_index,
            separate_index=frame.separate_index,
            end_index=None,
            result_text_hash=text_hash("".join(frame.result_parts)),
            broken=True,
            risk_flags=flags,
            source_id=frame.source_id,
        ))
        risks.append({"part_name": part_name, "node_index": frame.begin_index, "code": "unclosed_complex_field", "field_id": frame.field_id, "blocking": True})
    return fields, risks


def _scan_bookmarks(root: etree._Element, part_name: str, source_ids: dict[str, str]) -> tuple[list[BookmarkInstance], list[dict[str, Any]]]:
    bookmarks: list[BookmarkInstance] = []
    risks: list[dict[str, Any]] = []
    by_id: dict[str, BookmarkInstance] = {}
    names: set[str] = set()
    for node_index, element in enumerate(root.iter()):
        local = etree.QName(element).localname
        if local == "bookmarkStart":
            bookmark_id = _attribute_local(element, "id") or ""
            name = _attribute_local(element, "name") or ""
            item = BookmarkInstance(name, bookmark_id, part_name, node_index, source_id=_source_id_for_element(root, element, part_name, source_ids))
            bookmarks.append(item)
            if not bookmark_id or bookmark_id in by_id:
                item.broken = True
                risks.append({"part_name": part_name, "node_index": node_index, "code": "duplicate_or_missing_bookmark_id", "bookmark_id": bookmark_id, "blocking": True})
            else:
                by_id[bookmark_id] = item
            if not name or name in names:
                item.broken = True
                risks.append({"part_name": part_name, "node_index": node_index, "code": "duplicate_or_missing_bookmark_name", "name": name, "blocking": True})
            names.add(name)
        elif local == "bookmarkEnd":
            bookmark_id = _attribute_local(element, "id") or ""
            item = by_id.get(bookmark_id)
            if item is None or item.end_index is not None:
                risks.append({"part_name": part_name, "node_index": node_index, "code": "bookmark_end_without_unique_start", "bookmark_id": bookmark_id, "blocking": True})
            else:
                item.end_index = node_index
    for item in bookmarks:
        if item.end_index is None:
            item.broken = True
            risks.append({"part_name": part_name, "node_index": item.start_index, "code": "bookmark_missing_end", "bookmark_id": item.bookmark_id, "blocking": True})
    return bookmarks, risks


def _scan_paragraphs(root: etree._Element, part_name: str, source_ids: dict[str, str]) -> tuple[list[ParagraphTextMap], list[dict[str, Any]]]:
    maps: list[ParagraphTextMap] = []
    risks: list[dict[str, Any]] = []
    for paragraph_index, paragraph in enumerate(root.findall(f".//{W}p")):
        # lxml can materialize distinct Python proxy objects for the same XML
        # node, so an element-keyed dictionary is not a reliable identity map.
        # Resolve from document order instead and retain a deterministic part
        # fallback for paragraphs nested in tables, notes, headers, or TOCs.
        source_id = source_ids.get(root.getroottree().getpath(paragraph), f"{part_name}:p{paragraph_index + 1}")
        visible_parts: list[str] = []
        run_slices: list[RunSlice] = []
        paragraph_risks = sorted(_ancestor_and_descendant_risks(paragraph))
        position = 0
        runs = paragraph.findall(f".//{W}r")
        for run_index, run in enumerate(runs):
            run_start = position
            node_slices: list[NodeSlice] = []
            run_risks = sorted(_ancestor_and_descendant_risks(run))
            for node_index, node in enumerate(run.iter()):
                local = etree.QName(node).localname
                token = _visible_token(node)
                if token is None:
                    if local in _SPECIAL_RUN_TAGS:
                        run_risks.append(local)
                    continue
                start = position
                visible_parts.append(token)
                position += len(token)
                node_slices.append(NodeSlice(
                    node_index=node_index,
                    node_path=f"run[{run_index}]/node[{node_index}]",
                    span=TextSpan(start, position),
                    local_start=0,
                    local_end=len(token),
                    node_kind=local,
                    risk_flags=tuple(sorted(set(run_risks))),
                ))
            run_text = "".join(visible_parts)[run_start:position]
            if position > run_start or run_risks:
                run_slices.append(RunSlice(
                    run_index=run_index,
                    span=TextSpan(run_start, position),
                    local_start=0,
                    local_end=position - run_start,
                    text_hash=text_hash(run_text),
                    structural_fingerprint=_element_hash(run),
                    node_slices=tuple(node_slices),
                    risk_flags=tuple(sorted(set(run_risks))),
                ))
        visible = "".join(visible_parts)
        normalized = _normalize_visible_text(visible)
        maps.append(ParagraphTextMap(
            source_id=source_id,
            part_name=part_name,
            paragraph_index=paragraph_index,
            visible_text=visible,
            normalized_text=normalized,
            text_hash=text_hash(visible),
            structural_fingerprint=_element_hash(paragraph),
            run_slices=run_slices,
            risk_flags=paragraph_risks,
        ))
        for code in paragraph_risks:
            risks.append({"part_name": part_name, "node_index": paragraph_index, "source_id": source_id, "code": code, "blocking": code in {"revision", "content_control", "ole_object"}})
    return maps, risks


def _visible_tokens(element: etree._Element, *, include_field_instructions: bool) -> Iterable[str]:
    for node in element.iter():
        local = etree.QName(node).localname
        if local == "instrText" and include_field_instructions:
            yield node.text or ""
        elif local != "instrText":
            token = _visible_token(node)
            if token is not None:
                yield token


def _visible_token(element: etree._Element) -> str | None:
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


def _ancestor_and_descendant_risks(element: etree._Element) -> set[str]:
    risks: set[str] = set()
    current: etree._Element | None = element
    while current is not None:
        code = _RISK_TAGS.get(etree.QName(current).localname)
        if code:
            risks.add(code)
        current = current.getparent()
    for node in element.iter():
        code = _RISK_TAGS.get(etree.QName(node).localname)
        if code:
            risks.add(code)
    return risks


def _normalize_visible_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).replace("\u00a0", " ")
    return re.sub(r"[ \t]+", " ", value).strip()


def _attribute_local(element: etree._Element, name: str) -> str | None:
    for key, value in element.attrib.items():
        if etree.QName(key).localname == name:
            return str(value)
    return None


def _protection_enforced(element: etree._Element) -> bool:
    value = (_attribute_local(element, "enforcement") or "1").strip().casefold()
    return value not in {"0", "false", "off", "no"}


def _element_hash(element: etree._Element) -> str:
    return f"sha256:{hashlib.sha256(etree.tostring(element, with_tail=False)).hexdigest()}"


def _node_index(root: etree._Element, target: etree._Element) -> int:
    return next((index for index, item in enumerate(root.iter()) if item is target), -1)


def _source_id_for_element(root: etree._Element, element: etree._Element, part_name: str, source_ids: dict[str, str] | None = None) -> str:
    paragraph = element if etree.QName(element).localname == "p" else next(
        (ancestor for ancestor in element.iterancestors() if etree.QName(ancestor).localname == "p"),
        None,
    )
    if paragraph is None:
        return ""
    paragraph_path = root.getroottree().getpath(paragraph)
    if source_ids is not None:
        return source_ids.get(paragraph_path, "")
    if part_name != "word/document.xml":
        paragraphs = root.findall(f".//{W}p")
        paragraph_number = next(
            (
                index
                for index, item in enumerate(paragraphs, start=1)
                if root.getroottree().getpath(item) == paragraph_path
            ),
            0,
        )
        return f"{part_name}:p{paragraph_number}"
    body = root.find(f"{W}body")
    if body is None:
        return ""
    semantic_order = 0
    for child in body:
        local = etree.QName(child).localname
        if local in {"bookmarkStart", "bookmarkEnd"}:
            continue
        generated = local == "p" and _attribute_local(child, "rsidR") in {"F0F0F0F0", "F0F0F0F1", "F0F0F0F2"}
        if generated:
            continue
        semantic_order += 1
        if root.getroottree().getpath(child) == paragraph_path:
            return f"src_{semantic_order:06d}"
    return ""


def _paragraph_source_id_map(root: etree._Element, part_name: str) -> dict[str, str]:
    """Build the paragraph identity index once; callers remain O(n)."""

    tree = root.getroottree()
    paragraphs = root.findall(f".//{W}p")
    result = {
        tree.getpath(paragraph): f"{part_name}:p{index}"
        for index, paragraph in enumerate(paragraphs, start=1)
    }
    if part_name != "word/document.xml":
        return result
    body = root.find(f"{W}body")
    if body is None:
        return result
    semantic_order = 0
    for child in body:
        local = etree.QName(child).localname
        if local in {"bookmarkStart", "bookmarkEnd"}:
            continue
        if local == "p" and _attribute_local(child, "rsidR") in {"F0F0F0F0", "F0F0F0F1", "F0F0F0F2"}:
            continue
        semantic_order += 1
        if local == "p":
            result[tree.getpath(child)] = f"src_{semantic_order:06d}"
    return result
