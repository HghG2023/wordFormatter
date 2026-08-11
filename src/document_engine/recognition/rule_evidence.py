from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable


RULE_EVIDENCE_SCHEMA_VERSION = "rule-evidence-v1"
RULESET_VERSION = "enterprise-zh-en-v2"


@dataclass(frozen=True)
class RuleEvidence:
    """Explainable evidence; it is not an irreversible final classification."""

    evidence_id: str
    source_id: str
    rule_id: str
    supports_role: str
    weight: float
    suggested_level: int | None = None
    hard_constraint: bool = False
    detector: str = "rule"
    details: Dict[str, Any] = field(default_factory=dict)
    version: str = RULESET_VERSION

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


_DECIMAL = re.compile(r"^\s*(\d{1,3}(?:[.．]\d{1,3}){0,5})(?P<suffix>[、.．:：）)]|\s+|$)?")
_CHAPTER = re.compile(r"^\s*第[0-9零一二三四五六七八九十百千万]+[章节部篇](?:\s|$|(?=[A-Za-z\u3400-\u9fff]))")
_CHINESE_TOP = re.compile(r"^\s*[一二三四五六七八九十百千万]+[、.．]\s*")
_CHINESE_PAREN = re.compile(r"^\s*[（(][一二三四五六七八九十百千万]+[）)]\s*")
_PAREN_NUMBER = re.compile(r"^\s*\d+[）)]\s*")
_FIGURE = re.compile(r"^\s*(?:图\s*[-—–]?\s*\d+(?:[-.．]\d+)*|Figure\s+\d+(?:[-.]\d+)*|Fig\.?\s*\d+(?:[-.]\d+)*)", re.IGNORECASE)
_TABLE = re.compile(r"^\s*(?:表\s*[-—–]?\s*\d+(?:[-.．]\d+)*|Table\s+\d+(?:[-.]\d+)*)", re.IGNORECASE)


def generate_rule_evidence(feature_report: Dict[str, Any]) -> Dict[str, Any]:
    """Generate deterministic evidence for all source blocks."""

    evidence: list[RuleEvidence] = []
    counter = 1

    def add(source_id: str, rule_id: str, role: str, weight: float, *, level: int | None = None, hard: bool = False, **details: Any) -> None:
        nonlocal counter
        evidence.append(
            RuleEvidence(
                evidence_id=f"ev_{counter:06d}",
                source_id=source_id,
                rule_id=rule_id,
                supports_role=role,
                suggested_level=level,
                weight=round(weight, 4),
                hard_constraint=hard,
                details=details,
            )
        )
        counter += 1

    blocks = feature_report.get("blocks", [])
    for index, block in enumerate(blocks):
        source_id = str(block["source_id"])
        raw_type = str(block.get("object_kind", "paragraph"))
        text = str(block.get("text", "")).strip()
        style = block.get("style_features", {})
        layout = block.get("layout_features", {})
        content = block.get("content_features", {})
        relative_position = float(block.get("relative_position", 0.0))

        if raw_type == "table":
            add(source_id, "raw_table_fact", "table.normal", 1.0, hard=True, rows=content.get("row_count"), columns=content.get("column_count"))
            continue
        if raw_type == "figure_container":
            add(source_id, "raw_figure_container_fact", "figure.container", 1.0, hard=True, image_count=content.get("image_count", 0))
            continue
        if raw_type in {"unknown", "section_break", "page_break"}:
            add(source_id, "raw_passthrough_fact", "passthrough", 1.0, hard=True, raw_type=raw_type)
            continue

        if not text:
            add(source_id, "empty_paragraph", "passthrough", 0.99, hard=True)
            continue

        figure_match = _FIGURE.match(text)
        table_match = _TABLE.match(text)
        if figure_match:
            add(source_id, "figure_caption_prefix", "caption.figure", 0.98, matched_text=figure_match.group(0))
        if table_match:
            add(source_id, "table_caption_prefix", "caption.table", 0.98, matched_text=table_match.group(0))

        level = _heading_level(text, style)
        if level:
            numbered_prose = bool(content.get("ends_with_sentence_punctuation")) or len(text) > 80
            if numbered_prose:
                add(
                    source_id,
                    "numbered_paragraph_prefix",
                    "paragraph.normal",
                    0.90,
                    suggested_heading_level=level,
                    matched_text=text[:80],
                    text_length=len(text),
                )
            else:
                add(source_id, "explicit_heading_pattern", f"heading.level_{level}", 0.96, level=level, matched_text=text[:80])
        outline_level = layout.get("outline_level")
        numbering_level = layout.get("numbering_level")
        if isinstance(outline_level, int) and 0 <= outline_level <= 5:
            semantic_level = outline_level + 1
            add(
                source_id,
                "word_outline_level",
                f"heading.level_{semantic_level}",
                0.99,
                level=semantic_level,
                outline_level=outline_level,
            )
        if isinstance(numbering_level, int) and 0 <= numbering_level <= 5:
            semantic_level = numbering_level + 1
            add(
                source_id,
                "word_numbering_level",
                f"heading.level_{semantic_level}",
                0.99,
                level=semantic_level,
                numbering_level=numbering_level,
            )
        if relative_position <= 0.15:
            add(source_id, "front_matter_position", "document_title", 0.52, relative_position=relative_position)
        if (
            relative_position <= 0.15
            and len(text) <= 100
            and level is None
            and not figure_match
            and not table_match
            and not isinstance(outline_level, int)
            and not isinstance(numbering_level, int)
        ):
            add(source_id, "front_standalone_title_candidate", "document_title", 0.62, text_length=len(text))
        if layout.get("alignment") in {1, "CENTER (1)", "CENTER"}:
            add(source_id, "centered_paragraph", "document_title", 0.66)
        ratio = block.get("font_size_ratio_to_body")
        if ratio is not None and float(ratio) >= 1.25:
            add(source_id, "font_larger_than_body", "document_title", min(0.95, 0.60 + (float(ratio) - 1.0) * 0.5), ratio=ratio)

        if len(text) <= 60:
            add(source_id, "short_standalone_text", "heading.level_1", 0.42, text_length=len(text))
        if not text.endswith(("。", ".", "！", "!", "？", "?", "；", ";")):
            add(source_id, "no_sentence_terminator", "heading.level_1", 0.38)
        if float(style.get("bold_ratio", 0.0)) >= 0.75:
            add(source_id, "mostly_bold", "heading.level_1", 0.58, bold_ratio=style.get("bold_ratio"))
        if block.get("body_style_match"):
            add(source_id, "dominant_body_style", "paragraph.normal", 0.82)
        if len(text) >= 40:
            add(source_id, "long_sentence", "paragraph.normal", 0.80, text_length=len(text))
        if text.endswith(("。", ".", "！", "!", "？", "?", "；", ";")):
            add(source_id, "sentence_terminator", "paragraph.normal", 0.86)
        if layout.get("first_line_indent") not in {None, 0}:
            add(source_id, "first_line_indent", "paragraph.normal", 0.78)

        for reserved_text, role in {"参考文献": "references", "附录": "appendix", "摘要": "abstract", "目录": "toc", "致谢": "acknowledgement"}.items():
            if text == reserved_text or text.startswith(f"{reserved_text}："):
                add(source_id, "reserved_semantic_marker", role, 0.98, matched_text=reserved_text)

        if index:
            previous = blocks[index - 1]
            if previous.get("object_kind") == "figure_container" and figure_match:
                add(source_id, "figure_caption_adjacent_after", "caption.figure", 0.97, target_source_id=previous.get("source_id"))
        if index + 1 < len(blocks):
            following = blocks[index + 1]
            if following.get("object_kind") == "table" and table_match:
                add(source_id, "table_caption_adjacent_before", "caption.table", 0.97, target_source_id=following.get("source_id"))

    return {
        "schema_version": RULE_EVIDENCE_SCHEMA_VERSION,
        "ruleset_version": RULESET_VERSION,
        "document_id": feature_report.get("document_id", ""),
        "evidence": [item.to_dict() for item in evidence],
        "summary": {
            "evidence_count": len(evidence),
            "hard_constraint_count": sum(1 for item in evidence if item.hard_constraint),
            "source_count": len({item.source_id for item in evidence}),
        },
    }


def evidence_by_source(rule_evidence: Dict[str, Any] | Iterable[Dict[str, Any]]) -> Dict[str, list[Dict[str, Any]]]:
    """Index evidence in linear time."""

    values = rule_evidence.get("evidence", []) if isinstance(rule_evidence, dict) else rule_evidence
    indexed: Dict[str, list[Dict[str, Any]]] = {}
    for item in values:
        indexed.setdefault(str(item.get("source_id", "")), []).append(dict(item))
    return indexed


def explicit_heading_level(text: str) -> int | None:
    """Return the level encoded by a heading prefix, including CJK no-space forms."""

    match = _DECIMAL.match(text)
    if match:
        number = match.group(1)
        suffix = match.group("suffix")
        end = match.end(1)
        following = text[end : end + 1]
        # A bare number is a heading only when followed by a delimiter, space,
        # end-of-text, or title text.  Limit no-delimiter single-part numbers to
        # two digits so years such as "2026年..." remain ordinary prose.
        no_delimiter_title = bool(following and not following.isdigit() and number.count(".") + number.count("．") > 0)
        no_delimiter_top = bool(following and not following.isdigit() and number.isdigit() and len(number) <= 2)
        if suffix is not None or no_delimiter_title or no_delimiter_top:
            return min(6, number.replace("．", ".").count(".") + 1)
    if _CHAPTER.match(text) or _CHINESE_TOP.match(text):
        return 1
    if _CHINESE_PAREN.match(text):
        return 2
    if _PAREN_NUMBER.match(text):
        return 3
    return None


def caption_prefix_type(text: str) -> str | None:
    """Return the explicit caption kind without relying on ASCII word boundaries."""

    if _FIGURE.match(text):
        return "figure"
    if _TABLE.match(text):
        return "table"
    return None


def _heading_level(text: str, style: Dict[str, Any]) -> int | None:
    return explicit_heading_level(text)
