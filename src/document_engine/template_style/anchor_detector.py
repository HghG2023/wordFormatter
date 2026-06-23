from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List

from .anchor_mapping import StyleAnchor
from .errors import MappingConflictError
from .models import ParagraphScan, ScanSummary, TableCellParagraphScan

MARKER_RE = re.compile(r"\[\[style:([A-Za-z0-9_.-]+)\]\]")

DEFAULT_COPY_MODES = {
    "heading.1": "apply_paragraph_style",
    "heading.2": "apply_paragraph_style",
    "heading.3": "apply_paragraph_style",
    "paragraph.body": "apply_paragraph_style",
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
                confidence = 0.9 if semantic_id.startswith("heading.") or semantic_id.startswith("caption.") else 0.86
                anchors.append(_paragraph_anchor(semantic_id, paragraph, "rule_detected", confidence, _rule_reason(semantic_id)))
            elif semantic_id == "table.default" and scan.tables:
                table = scan.tables[0]
                anchors.append(
                    StyleAnchor(
                        semantic_id=semantic_id,
                        anchor_type="table",
                        table_index=table.table_index,
                        text_sample=table.text_sample,
                        copy_mode=DEFAULT_COPY_MODES[semantic_id],
                        source="rule_detected",
                        confidence=0.86,
                        reason="选择模板中第一个可用表格作为默认表格锚点。",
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
        "heading.level_1": "heading.1",
        "heading.level_2": "heading.2",
        "heading.level_3": "heading.3",
        "heading_1": "heading.1",
        "heading_2": "heading.2",
        "heading_3": "heading.3",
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
    if semantic_id.startswith("heading."):
        level = semantic_id.rsplit(".", 1)[-1]
        return _best(candidates, lambda item: _heading_score(item, level))
    if semantic_id == "paragraph.body":
        return _best(candidates, _body_score)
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
    style = f"{paragraph.style_name or ''} {paragraph.style_id or ''}".lower()
    score = 0
    if len(text) <= 40:
        score += 1
    if "标题" in style or "heading" in style:
        score += 3
    if level in style:
        score += 2
    if re.match(r"^(第[一二三四五六七八九十百]+[章节]|[一二三四五六七八九十]+[、.．]|[0-9]+[.．、])", text):
        score += 2
    return score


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
    if semantic_id.startswith("heading."):
        return "规则识别：文本和样式形态接近标题。"
    if semantic_id == "paragraph.body":
        return "规则识别：文本较长且样式形态接近正文。"
    if semantic_id.startswith("caption."):
        return "规则识别：文本和样式形态接近题注。"
    return "规则识别候选。"
