from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Iterable

from document_engine.raw.schema import RawDocument, RawItem
from document_engine.recognition.decision_orchestrator import build_decision_request
from document_engine.recognition.feature_builder import build_feature_report
from document_engine.recognition.providers.base import StructureDecisionProvider
from document_engine.recognition.providers.rule_only import RuleOnlyDecisionProvider
from document_engine.recognition.rule_evidence import generate_rule_evidence

from .anchor_detector import DEFAULT_COPY_MODES, normalize_semantic_id
from .anchor_mapping import StyleAnchor
from .models import ParagraphScan, ScanSummary


def detect_semantic_content_anchors(
    scan: ScanSummary,
    required_semantic_ids: Iterable[str],
    provider: StructureDecisionProvider | None = None,
) -> list[StyleAnchor]:
    """Classify sampled template content and map each role to a style actually in use."""

    paragraphs = [item for item in scan.paragraphs if item.text.strip() or item.has_drawing or item.has_image]
    if not paragraphs:
        return []
    selected_provider = provider or RuleOnlyDecisionProvider()
    raw = RawDocument(
        document_id=f"template:{scan.source_sha256}",
        source_path=scan.source_filename,
        source_format="docx-template-sample",
        source_sha256=f"sha256:{scan.source_sha256}",
        items=[_raw_item(item) for item in paragraphs],
        metadata={"sampling": scan.sampling},
    )
    features = build_feature_report(raw)
    request = build_decision_request(raw, features, generate_rule_evidence(features))
    response = selected_provider.decide(request)
    response.validate(request)

    required = {normalize_semantic_id(item) for item in required_semantic_ids}
    by_source = {f"template_paragraph:{item.paragraph_index}": item for item in paragraphs}
    global_usage = {
        (str(item.get("style_id", "")), str(item.get("style_name", ""))): int(item.get("count", 0))
        for item in scan.paragraph_style_usage
    }
    grouped: Dict[tuple[str, str, str], list[tuple[float, ParagraphScan]]] = defaultdict(list)
    for decision in response.decisions:
        semantic_id = normalize_semantic_id(decision.role)
        paragraph = by_source.get(decision.source_id)
        if semantic_id not in required or paragraph is None or not (paragraph.style_id or paragraph.style_name):
            continue
        grouped[(semantic_id, paragraph.style_id or "", paragraph.style_name or "")].append((decision.confidence, paragraph))

    by_role: Dict[str, list[tuple[tuple[float, int, int, int], StyleAnchor]]] = defaultdict(list)
    provider_type = str(getattr(selected_provider, "provider_type", type(selected_provider).__name__))
    source = "content_semantics" if provider_type == "rule-only" else "ai_content"
    for (semantic_id, style_id, style_name), matches in grouped.items():
        representative_confidence, representative = max(matches, key=lambda item: (item[0], -item[1].paragraph_index))
        usage_count = global_usage.get((style_id, style_name), 0)
        confidence = round(sum(item[0] for item in matches) / len(matches), 4)
        anchor = StyleAnchor(
            semantic_id=semantic_id,
            anchor_type="paragraph",
            paragraph_index=representative.paragraph_index,
            text_sample=representative.text_sample,
            style_id=style_id or None,
            style_name=style_name or None,
            copy_mode=DEFAULT_COPY_MODES.get(semantic_id, "apply_paragraph_style"),
            source=source,
            confidence=confidence,
            reason=(
                f"模板抽样内容由 {provider_type} 判定为该语义角色；"
                f"样本命中 {len(matches)} 次，样式在模板正文实际使用 {usage_count} 次。"
            ),
        )
        rank = (representative_confidence, len(matches), usage_count, -representative.paragraph_index)
        by_role[semantic_id].append((rank, anchor))
    return [max(candidates, key=lambda item: item[0])[1] for _, candidates in sorted(by_role.items())]


def _raw_item(paragraph: ParagraphScan) -> RawItem:
    raw_type = "figure_container" if paragraph.has_image or paragraph.has_drawing else "paragraph"
    return RawItem(
        source_ref=f"template_paragraph:{paragraph.paragraph_index}",
        raw_type=raw_type,
        text=paragraph.text,
        order_index=paragraph.paragraph_index,
        style_features={
            "style_id": paragraph.style_id or "",
            "style_name": paragraph.style_name or "",
            "run_count": paragraph.run_count,
            "dominant_font_size_emu": paragraph.dominant_font_size_emu,
            "bold_ratio": paragraph.bold_ratio,
            "italic_ratio": paragraph.italic_ratio,
        },
        layout_features={
            "alignment": paragraph.alignment,
            "left_indent": paragraph.left_indent,
            "first_line_indent": paragraph.first_line_indent,
            "space_before": paragraph.space_before,
            "space_after": paragraph.space_after,
            "line_spacing": paragraph.line_spacing,
            "keep_with_next": paragraph.keep_with_next,
            "keep_together": paragraph.keep_together,
            "page_break_before": paragraph.page_break_before,
            "outline_level": paragraph.outline_level,
            "numbering_level": paragraph.numbering_level,
        },
        content_features={
            "has_image": paragraph.has_image,
            "has_drawing": paragraph.has_drawing,
            "text_length": paragraph.text_length,
        },
    )
