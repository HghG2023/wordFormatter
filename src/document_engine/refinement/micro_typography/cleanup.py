from __future__ import annotations

import re
from typing import Any, Mapping

from document_engine.refinement.contracts import TextSpan
from document_engine.utils.hashing import canonical_hash

from .contracts import CleanupFinding, ContextPath
from .segmentation import Token, grapheme_boundaries


_CJK = r"\u3400-\u9fff\uf900-\ufaff"
_CLOSING = "，。！？；：、）】》〉」』”’"
_OPENING = "（【《〈「『“‘"
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def analyze_whitespace(
    source_id: str,
    object_id: str,
    text: str,
    context: ContextPath,
    tokens: list[Token],
    config: Mapping[str, Any],
    *,
    structural_risks: tuple[str, ...] = (),
    table_address: dict[str, int] | None = None,
    table_profile: Mapping[str, Any] | None = None,
) -> list[CleanupFinding]:
    result: list[CleanupFinding] = []
    spaces = dict(config.get("spaces", {}))
    tabs = dict(config.get("tabs", {}))
    table_cleanup = dict((table_profile or {}).get("cleanup", {}))
    table_cleanup_enabled = context.container_type == "table_cell" and bool(table_cleanup.get("enabled", False))
    permitted_structural = set()
    if table_cleanup_enabled and table_cleanup.get("remove_manual_line_breaks", True):
        permitted_structural.update({"br", "cr"})
    if table_cleanup_enabled and table_cleanup.get("remove_redundant_tabs", True):
        permitted_structural.add("tab")
    if set(structural_risks) - permitted_structural:
        return result
    candidates: list[tuple[str, int, int, str, str]] = []
    if table_cleanup_enabled:
        candidates.extend(_table_cell_whitespace_candidates(text, table_cleanup))
    elif spaces.get("enabled", False):
        if spaces.get("trim_cjk_leading_trailing", True):
            match = re.match(rf"^ +(?=[{_CJK}])", text)
            if match:
                candidates.append(("cjk_leading_spaces", match.start(), match.end(), match.group(0), ""))
            match = re.search(rf"(?<=[{_CJK}{re.escape(_CLOSING)}]) +$", text)
            if match:
                candidates.append(("cjk_trailing_spaces", match.start(), match.end(), match.group(0), ""))
        if spaces.get("collapse_redundant_normal_spaces", True):
            for match in re.finditer(rf"(?<=[{_CJK}]) {{2,}}(?=[{_CJK}])", text):
                candidates.append(("redundant_cjk_spaces", match.start(), match.end(), match.group(0), ""))
        if spaces.get("remove_space_before_cjk_closing_punctuation", True):
            for match in re.finditer(rf" +(?=[{re.escape(_CLOSING)}])", text):
                candidates.append(("space_before_cjk_closing_punctuation", match.start(), match.end(), match.group(0), ""))
        if spaces.get("remove_space_after_cjk_opening_punctuation", True):
            for match in re.finditer(rf"(?<=[{re.escape(_OPENING)}]) +", text):
                candidates.append(("space_after_cjk_opening_punctuation", match.start(), match.end(), match.group(0), ""))
        for match in _CONTROL.finditer(text):
            candidates.append(("illegal_control_character", match.start(), match.end(), match.group(0), ""))
    if not table_cleanup_enabled and tabs.get("enabled", False) and context.container_type == "body":
        # A repeated tab surrounded by CJK is a strong pasted-spacing signal.
        for match in re.finditer(rf"(?<=[{_CJK}])\t{{2,}}(?=[{_CJK}])", text):
            candidates.append(("redundant_tab", match.start(), match.end(), match.group(0), ""))
    boundaries = grapheme_boundaries(text)
    for kind, start, end, before, after in candidates:
        protected = [token.kind for token in tokens if token.protected and token.start < end and start < token.end]
        table_header_spacing = (
            context.semantic_role == "table.header"
            and kind != "illegal_control_character"
            and not table_cleanup_enabled
        )
        safe = (
            start in boundaries and end in boundaries and not protected
            and "\u00a0" not in before and "\u202f" not in before
            and not table_header_spacing
        )
        digest = canonical_hash({"source": source_id, "kind": kind, "span": [start, end], "before": before, "after": after})
        result.append(CleanupFinding(
            finding_id=f"cleanup_{digest.split(':', 1)[1][:20]}",
            source_id=source_id,
            object_id=object_id,
            kind=kind,
            source_span=TextSpan(start, end),
            evidence=("exact_span", "grapheme_boundary", "protected_token_scan"),
            risk="low" if safe else "high",
            safe_to_apply=safe,
            review_reason=None if safe else (
                "table_header_spacing_may_be_layout_significant"
                if table_header_spacing
                else f"protected_or_unstable_span:{','.join(protected) or 'boundary'}"
            ),
            exact_before=before,
            exact_after=after,
            table_address=table_address,
        ))
    return _deduplicate(result)


def classify_empty_paragraph(
    source_id: str,
    object_id: str,
    paragraph_element: Any,
    context: ContextPath,
    *,
    consecutive_index: int,
    config: Mapping[str, Any],
    table_profile: Mapping[str, Any] | None = None,
    table_address: dict[str, int] | None = None,
    table_paragraph_count: int = 1,
    table_non_empty_count: int = 0,
    table_paragraph_index: int = 0,
) -> CleanupFinding | None:
    from lxml import etree

    table_cleanup = dict((table_profile or {}).get("cleanup", {}))
    table_cleanup_enabled = context.container_type == "table_cell" and bool(
        table_cleanup.get("enabled", False)
        and table_cleanup.get("delete_redundant_empty_paragraphs", True)
    )
    if not bool(config.get("blank_paragraphs", {}).get("enabled", False)) and not table_cleanup_enabled:
        return None
    visible = "".join(node.text or "" for node in paragraph_element.iter() if etree.QName(node).localname == "t")
    if visible.strip():
        return None
    locals_present = {etree.QName(node).localname for node in paragraph_element.iter()}
    prohibited = {
        "sectPr", "br", "lastRenderedPageBreak", "drawing", "pict", "object", "fldChar", "instrText",
        "bookmarkStart", "bookmarkEnd", "commentRangeStart", "commentRangeEnd", "commentReference",
        "footnoteReference", "endnoteReference", "sdt", "ins", "del", "moveFrom", "moveTo", "oMath", "oMathPara", "hyperlink",
    }
    structural = sorted(locals_present & prohibited)
    ppr = next((child for child in paragraph_element if etree.QName(child).localname == "pPr"), None)
    visual_properties = set()
    if ppr is not None:
        visual_properties = {etree.QName(child).localname for child in ppr} & {"pBdr", "shd", "tabs", "pageBreakBefore", "keepNext", "keepLines"}
    container_required = context.container_type == "table_cell"
    safe_table_delete = bool(
        table_cleanup_enabled
        and table_paragraph_count > 1
        and (table_non_empty_count > 0 or table_paragraph_index > 0)
        and not structural
        and not visual_properties
    )
    safe = safe_table_delete or (consecutive_index > 0 and not structural and not visual_properties and not container_required)
    kind = "redundant_table_cell_empty_paragraph" if safe_table_delete else "spacing_candidate" if safe else (
        "container_required" if container_required else "structural_empty" if structural else "anchored_empty" if visual_properties else "unknown_empty"
    )
    digest = canonical_hash({"source": source_id, "kind": kind, "xml": etree.tostring(paragraph_element).decode("utf-8", "replace")})
    return CleanupFinding(
        finding_id=f"cleanup_{digest.split(':', 1)[1][:20]}",
        source_id=source_id,
        object_id=object_id,
        kind=kind,
        source_span=None,
        evidence=tuple(["visually_empty"] + [f"structure:{value}" for value in structural] + [f"pPr:{value}" for value in sorted(visual_properties)]),
        risk="medium" if safe else "high",
        safe_to_apply=safe,
        review_reason=None if safe else ("container_required" if container_required else "not_proven_redundant"),
        table_address=table_address,
    )


def _table_cell_whitespace_candidates(text: str, config: Mapping[str, Any]) -> list[tuple[str, int, int, str, str]]:
    candidates: list[tuple[str, int, int, str, str]] = []
    content_start = 0
    content_end = len(text)
    if config.get("trim_cell_edges", True):
        leading = re.match(r"^[ \u3000]+", text)
        if leading:
            candidates.append(("table_cell_leading_spaces", leading.start(), leading.end(), leading.group(0), ""))
            content_start = leading.end()
        trailing = re.search(r"[ \u3000]+$", text)
        if trailing and trailing.start() >= content_start:
            candidates.append(("table_cell_trailing_spaces", trailing.start(), trailing.end(), trailing.group(0), ""))
            content_end = trailing.start()
    if config.get("collapse_redundant_spaces", True):
        for match in re.finditer(r"[ \u3000]+", text[content_start:content_end]):
            start = content_start + match.start()
            end = content_start + match.end()
            before = text[start:end]
            left = text[start - 1] if start else ""
            right = text[end] if end < len(text) else ""
            after = "" if _space_is_layout_only(left, right) else " "
            if before != after:
                candidates.append(("table_cell_redundant_spaces", start, end, before, after))
    if config.get("remove_manual_line_breaks", True):
        for match in re.finditer(r"\n+", text):
            left = text[match.start() - 1] if match.start() else ""
            right = text[match.end()] if match.end() < len(text) else ""
            after = " " if _needs_word_separator(left, right) else ""
            candidates.append(("table_cell_manual_line_break", match.start(), match.end(), match.group(0), after))
    if config.get("remove_redundant_tabs", True):
        for match in re.finditer(r"\t+", text):
            left = text[match.start() - 1] if match.start() else ""
            right = text[match.end()] if match.end() < len(text) else ""
            after = " " if _needs_word_separator(left, right) else ""
            candidates.append(("table_cell_redundant_tab", match.start(), match.end(), match.group(0), after))
    for match in _CONTROL.finditer(text):
        candidates.append(("illegal_control_character", match.start(), match.end(), match.group(0), ""))
    return candidates


def _space_is_layout_only(left: str, right: str) -> bool:
    if not left or not right:
        return True
    if left in _OPENING or right in _CLOSING:
        return True
    return bool(re.fullmatch(rf"[{_CJK}]", left) and re.fullmatch(rf"[{_CJK}]", right))


def _needs_word_separator(left: str, right: str) -> bool:
    return bool(left and right and left.isascii() and right.isascii() and left.isalnum() and right.isalnum())


def _deduplicate(values: list[CleanupFinding]) -> list[CleanupFinding]:
    chosen: dict[tuple[int, int], CleanupFinding] = {}
    for item in sorted(values, key=lambda value: (value.source_span.start if value.source_span else -1, -(value.source_span.length if value.source_span else 0), value.kind)):
        assert item.source_span is not None
        key = (item.source_span.start, item.source_span.end)
        chosen.setdefault(key, item)
    return sorted(chosen.values(), key=lambda item: (item.source_span.start if item.source_span else -1, item.kind))
