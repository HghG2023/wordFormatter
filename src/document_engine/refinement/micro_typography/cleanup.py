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
) -> list[CleanupFinding]:
    result: list[CleanupFinding] = []
    spaces = dict(config.get("spaces", {}))
    tabs = dict(config.get("tabs", {}))
    if structural_risks:
        return result
    candidates: list[tuple[str, int, int, str, str]] = []
    if spaces.get("enabled", False):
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
    if tabs.get("enabled", False) and context.container_type == "body":
        # A repeated tab surrounded by CJK is a strong pasted-spacing signal.
        for match in re.finditer(rf"(?<=[{_CJK}])\t{{2,}}(?=[{_CJK}])", text):
            candidates.append(("redundant_tab", match.start(), match.end(), match.group(0), ""))
    boundaries = grapheme_boundaries(text)
    for kind, start, end, before, after in candidates:
        protected = [token.kind for token in tokens if token.protected and token.start < end and start < token.end]
        table_header_spacing = context.semantic_role == "table.header" and kind != "illegal_control_character"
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
) -> CleanupFinding | None:
    from lxml import etree

    if not bool(config.get("blank_paragraphs", {}).get("enabled", False)):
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
    safe = consecutive_index > 0 and not structural and not visual_properties and not container_required
    kind = "spacing_candidate" if safe else (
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
    )


def _deduplicate(values: list[CleanupFinding]) -> list[CleanupFinding]:
    chosen: dict[tuple[int, int], CleanupFinding] = {}
    for item in sorted(values, key=lambda value: (value.source_span.start if value.source_span else -1, -(value.source_span.length if value.source_span else 0), value.kind)):
        assert item.source_span is not None
        key = (item.source_span.start, item.source_span.end)
        chosen.setdefault(key, item)
    return sorted(chosen.values(), key=lambda item: (item.source_span.start if item.source_span else -1, item.kind))
