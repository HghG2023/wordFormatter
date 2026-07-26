from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, Iterable, List

from .anchor_mapping import StyleAnchor
from .errors import MappingConflictError
from .models import ParagraphScan, ScanSummary, TableCellParagraphScan

MARKER_RE = re.compile(r"\[\[style:([A-Za-z0-9_.-]+)\]\]")

DEFAULT_COPY_MODES = {
    "document_title": "apply_paragraph_style",
    **{f"heading.{level}": "apply_paragraph_style" for level in range(1, 7)},
    "paragraph.body": "apply_paragraph_style",
    "figure.container": "apply_paragraph_style",
    "caption.figure": "apply_paragraph_style",
    "caption.table": "apply_paragraph_style",
    "table.default": "apply_table_style",
}


class AnchorDetector:
    def detect(
        self,
        scan: ScanSummary,
        required_semantic_ids: Iterable[str],
        anchor_hints: Dict[str, Any] | None = None,
    ) -> Dict[str, StyleAnchor]:
        required = list(required_semantic_ids)
        hints = anchor_hints or {}
        candidates: Dict[str, List[StyleAnchor]] = {semantic_id: [] for semantic_id in required}
        for anchor in self.detect_by_marker(scan):
            if anchor.semantic_id in candidates:
                candidates[anchor.semantic_id].append(anchor)
        for anchor in self.detect_by_anchor_table(scan, required):
            candidates.setdefault(anchor.semantic_id, []).append(anchor)
        for anchor in self.detect_by_hint(scan, hints):
            if anchor.semantic_id in candidates:
                candidates[anchor.semantic_id].append(anchor)
        for anchor in self.detect_by_rule(scan, required):
            if anchor.semantic_id in candidates:
                candidates[anchor.semantic_id].append(anchor)
        return {semantic_id: self._choose(semantic_id, items) for semantic_id, items in candidates.items() if items}

    def detect_by_marker(self, scan: ScanSummary) -> List[StyleAnchor]:
        anchors: List[StyleAnchor] = []
        for paragraph in scan.paragraphs:
            match = MARKER_RE.search(paragraph.text)
            if not match:
                continue
            semantic_id = normalize_semantic_id(match.group(1))
            anchors.append(_paragraph_anchor(semantic_id, paragraph, "explicit_marker", 1.0, "段落包含显式样式锚点标记。"))
        return anchors

    def detect_by_anchor_table(self, scan: ScanSummary, required_semantic_ids: Iterable[str]) -> List[StyleAnchor]:
        required = {normalize_semantic_id(item) for item in required_semantic_ids}
        anchors: List[StyleAnchor] = []
        for table in scan.tables:
            for row_index, row in enumerate(table.cells):
                if len(row) < 2:
                    continue
                semantic_id = normalize_semantic_id(row[0])
                if semantic_id not in required:
                    continue
                cell_para = _first_cell_paragraph(table.cell_paragraphs, row_index, 1)
                if cell_para:
                    anchors.append(_cell_paragraph_anchor(semantic_id, cell_para, "anchor_table", 1.0, "样式锚点表中声明的示例单元格。"))
        return anchors

    def detect_by_hint(self, scan: ScanSummary, anchor_hints: Dict[str, Any]) -> List[StyleAnchor]:
        anchors: List[StyleAnchor] = []
        for raw_semantic_id, hint in anchor_hints.items():
            semantic_id = normalize_semantic_id(raw_semantic_id)
            paragraph = _paragraph_by_hint(scan.paragraphs, hint or {})
            if paragraph:
                anchors.append(_paragraph_anchor(semantic_id, paragraph, "user_hint", 0.95, "用户或上游流程指定的锚点 hint。"))
        return anchors

    def detect_by_rule(self, scan: ScanSummary, required_semantic_ids: Iterable[str]) -> List[StyleAnchor]:
        anchors: List[StyleAnchor] = []
        required = {normalize_semantic_id(item) for item in required_semantic_ids}
        for semantic_id in required:
            paragraph = _rule_pick_paragraph(scan.paragraphs, semantic_id)
            if paragraph:
                confidence = 0.9 if semantic_id == "document_title" or semantic_id.startswith("heading.") or semantic_id.startswith("caption.") else 0.86
                anchors.append(_paragraph_anchor(semantic_id, paragraph, "rule_detected", confidence, _rule_reason(semantic_id)))
            elif semantic_id.startswith("heading."):
                style = _heading_style_definition(scan, semantic_id.rsplit(".", 1)[-1])
                if style:
                    anchors.append(
                        StyleAnchor(
                            semantic_id=semantic_id,
                            anchor_type="style",
                            style_id=style.style_id,
                            style_name=style.name,
                            copy_mode=DEFAULT_COPY_MODES[semantic_id],
                            source="rule_detected",
                            confidence=0.86,
                            reason="模板中存在与标题级别精确匹配的段落样式定义。",
                        )
                    )
            elif semantic_id == "table.default":
                table = _dominant_styled_table(scan)
                if table is None:
                    continue
                anchors.append(
                    StyleAnchor(
                        semantic_id=semantic_id,
                        anchor_type="table",
                        table_index=table.table_index,
                        text_sample=table.text_sample,
                        style_id=table.style_id,
                        style_name=table.style_name,
                        copy_mode=DEFAULT_COPY_MODES[semantic_id],
                        source="rule_detected",
                        confidence=0.86,
                        reason="选择模板中出现次数最多的表格样式作为默认表格锚点。",
                    )
                )
        return anchors

    def _choose(self, semantic_id: str, candidates: List[StyleAnchor]) -> StyleAnchor:
        priority = {"explicit_marker": 5, "anchor_table": 4, "user_hint": 3, "rule_detected": 2, "ai_candidate": 1}
        ordered = sorted(candidates, key=lambda item: (priority.get(item.source, 0), item.confidence), reverse=True)
        if len(ordered) > 1:
            first = ordered[0]
            second = ordered[1]
            if first.source == second.source and abs(first.confidence - second.confidence) < 0.02:
                raise MappingConflictError(
                    f"Conflicting anchors for {semantic_id}",
                    {"semantic_id": semantic_id, "candidates": [item.to_dict() for item in ordered]},
                )
        return ordered[0]


def normalize_semantic_id(value: Any) -> str:
    text = str(value or "").strip()
    aliases = {
        **{f"heading.level_{level}": f"heading.{level}" for level in range(1, 7)},
        **{f"heading_{level}": f"heading.{level}" for level in range(1, 7)},
        "paragraph.normal": "paragraph.body",
        "paragraph": "paragraph.body",
        "body": "paragraph.body",
        "figure": "caption.figure",
        "image": "caption.figure",
        "table": "caption.table",
        "table.normal": "table.default",
    }
    return aliases.get(text, text)


def semantic_id_for_style_key(style_key: str | None) -> str | None:
    if not style_key:
        return None
    return normalize_semantic_id(style_key)


def style_key_for_semantic_id(semantic_id: str) -> str:
    """Translate one canonical template anchor id into the runtime style role."""

    normalized = normalize_semantic_id(semantic_id)
    aliases = {
        "paragraph.body": "paragraph.normal",
        "table.default": "table.normal",
        **{f"heading.{level}": f"heading.level_{level}" for level in range(1, 7)},
    }
    return aliases.get(normalized, normalized)


def _paragraph_anchor(semantic_id: str, paragraph: ParagraphScan, source: str, confidence: float, reason: str) -> StyleAnchor:
    return StyleAnchor(
        semantic_id=semantic_id,
        anchor_type="paragraph",
        paragraph_index=paragraph.paragraph_index,
        text_sample=paragraph.text_sample,
        style_id=paragraph.style_id,
        style_name=paragraph.style_name,
        copy_mode=DEFAULT_COPY_MODES.get(semantic_id, "apply_paragraph_style"),
        source=source,
        confidence=confidence,
        reason=reason,
    )


def _cell_paragraph_anchor(semantic_id: str, paragraph: TableCellParagraphScan, source: str, confidence: float, reason: str) -> StyleAnchor:
    return StyleAnchor(
        semantic_id=semantic_id,
        anchor_type="paragraph",
        table_index=paragraph.table_index,
        row_index=paragraph.row_index,
        cell_index=paragraph.cell_index,
        paragraph_index=paragraph.paragraph_index,
        text_sample=paragraph.text_sample,
        style_id=paragraph.style_id,
        style_name=paragraph.style_name,
        copy_mode=DEFAULT_COPY_MODES.get(semantic_id, "apply_paragraph_style"),
        source=source,
        confidence=confidence,
        reason=reason,
    )


def _first_cell_paragraph(paragraphs: List[TableCellParagraphScan], row_index: int, cell_index: int) -> TableCellParagraphScan | None:
    for paragraph in paragraphs:
        if paragraph.row_index == row_index and paragraph.cell_index == cell_index and paragraph.text.strip():
            return paragraph
    return None


def _paragraph_by_hint(paragraphs: List[ParagraphScan], hint: Dict[str, Any]) -> ParagraphScan | None:
    if "paragraph_index" in hint:
        index = int(hint["paragraph_index"])
        for paragraph in paragraphs:
            if paragraph.paragraph_index == index:
                return paragraph
    text_contains = hint.get("text_contains")
    if text_contains:
        for paragraph in paragraphs:
            if str(text_contains) in paragraph.text:
                return paragraph
    style_name = hint.get("style_name")
    if style_name:
        for paragraph in paragraphs:
            if paragraph.style_name == style_name:
                return paragraph
    return None


def _rule_pick_paragraph(paragraphs: List[ParagraphScan], semantic_id: str) -> ParagraphScan | None:
    candidates = [paragraph for paragraph in paragraphs if paragraph.text.strip()]
    if semantic_id == "document_title":
        return candidates[0] if candidates else None
    if semantic_id.startswith("heading."):
        level = semantic_id.rsplit(".", 1)[-1]
        return _best(candidates, lambda item: _heading_score(item, level))
    if semantic_id == "paragraph.body":
        return _best(candidates, _body_score)
    if semantic_id == "figure.container":
        return _dominant_styled_paragraph([paragraph for paragraph in paragraphs if paragraph.has_image or paragraph.has_drawing])
    if semantic_id == "caption.figure":
        return _best(candidates, lambda item: _caption_score(item, "图", "figure"))
    if semantic_id == "caption.table":
        return _best(candidates, lambda item: _caption_score(item, "表", "table"))
    return None


def _best(candidates: List[ParagraphScan], scorer) -> ParagraphScan | None:
    scored = [(scorer(item), item) for item in candidates]
    scored = [(score, item) for score, item in scored if score > 0]
    if not scored:
        return None
    scored.sort(key=lambda pair: (pair[0], -pair[1].paragraph_index), reverse=True)
    return scored[0][1]


def _heading_score(paragraph: ParagraphScan, level: str) -> int:
    text = paragraph.text.strip()
    style = str(paragraph.style_name or "").strip()
    style_level = _heading_style_level(style)
    number_level = _numbered_heading_level(text)
    expected_level = int(level)
    if style_level is not None and style_level != expected_level:
        return 0
    if style_level is None and number_level != expected_level:
        return 0
    score = 0
    if len(text) <= 40:
        score += 1
    if style_level == expected_level:
        score += 3
        score += 2
    if number_level == expected_level:
        score += 2
    return score


def _numbered_heading_level(text: str) -> int | None:
    match = re.match(r"^\s*(\d+(?:[.．]\d+)*)[.．、]?", text)
    if match:
        return len(re.split(r"[.．]", match.group(1)))
    if re.match(r"^第[一二三四五六七八九十百]+章", text) or re.match(r"^[一二三四五六七八九十]+、", text):
        return 1
    if re.match(r"^第[一二三四五六七八九十百]+节", text):
        return 2
    return None


def _heading_style_definition(scan: ScanSummary, level: str):
    for style in scan.styles:
        if _heading_style_level(style.name) == int(level):
            return style
    return None


def _heading_style_level(style_name: str) -> int | None:
    match = re.search(r"(?:heading|标题)[ _.-]*([1-6])$", str(style_name or "").strip(), flags=re.IGNORECASE)
    return int(match.group(1)) if match else None


def _dominant_styled_paragraph(paragraphs: List[ParagraphScan]) -> ParagraphScan | None:
    styled = [paragraph for paragraph in paragraphs if paragraph.style_id or paragraph.style_name]
    if not styled:
        return None
    counts = Counter((paragraph.style_id, paragraph.style_name) for paragraph in styled)
    best_count = max(counts.values())
    best_keys = {key for key, count in counts.items() if count == best_count}
    return min((paragraph for paragraph in styled if (paragraph.style_id, paragraph.style_name) in best_keys), key=lambda item: item.paragraph_index)


def _dominant_styled_table(scan: ScanSummary):
    styled = [table for table in scan.tables if table.style_id or table.style_name]
    if not styled:
        return None
    counts = Counter((table.style_id, table.style_name) for table in styled)
    best_count = max(counts.values())
    best_keys = {key for key, count in counts.items() if count == best_count}
    return min((table for table in styled if (table.style_id, table.style_name) in best_keys), key=lambda item: item.table_index)


def _body_score(paragraph: ParagraphScan) -> int:
    text = paragraph.text.strip()
    style = f"{paragraph.style_name or ''} {paragraph.style_id or ''}".lower()
    score = 0
    if len(text) >= 20:
        score += 3
    if "正文" in style or "normal" in style or "body" in style:
        score += 3
    if not text.startswith(("图", "表")):
        score += 1
    if "标题" not in style and "heading" not in style:
        score += 1
    return score


def _caption_score(paragraph: ParagraphScan, zh_prefix: str, en_word: str) -> int:
    text = paragraph.text.strip()
    style = f"{paragraph.style_name or ''} {paragraph.style_id or ''}".lower()
    has_text_signal = text.startswith(zh_prefix) and re.search(r"\d|[一二三四五六七八九十]", text)
    has_style_signal = "caption" in style or "题注" in style or zh_prefix in style or en_word in style
    if not has_text_signal and not has_style_signal:
        return 0
    score = 0
    if has_text_signal:
        score += 4
    if len(text) <= 80:
        score += 1
    if has_style_signal:
        score += 3
    return score


def _rule_reason(semantic_id: str) -> str:
    if semantic_id == "document_title":
        return "规则识别：选择模板首个非空段落作为文档主标题锚点。"
    if semantic_id.startswith("heading."):
        return "规则识别：文本和样式形态接近标题。"
    if semantic_id == "paragraph.body":
        return "规则识别：文本较长且样式形态接近正文。"
    if semantic_id == "figure.container":
        return "规则识别：选择包含图片或 drawing 的段落样式。"
    if semantic_id.startswith("caption."):
        return "规则识别：文本和样式形态接近题注。"
    return "规则识别候选。"
