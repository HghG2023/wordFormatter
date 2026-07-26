from __future__ import annotations

from collections import Counter
from statistics import median
from typing import Any, Dict

from document_engine.raw.schema import RawDocument, RawItem


def build_feature_report(raw_document: RawDocument, context_radius: int = 2) -> Dict[str, Any]:
    """Build deterministic document-level features and bounded context windows."""

    paragraphs = [item for item in raw_document.items if item.raw_type in {"paragraph", "figure_container"}]
    style_counts = Counter(
        str(item.style_features.get("style_id") or item.style_features.get("style_name") or "")
        for item in paragraphs
        if item.text.strip()
    )
    font_sizes = [
        int(item.style_features["dominant_font_size_emu"])
        for item in paragraphs
        if item.style_features.get("dominant_font_size_emu") is not None and item.text.strip()
    ]
    body_style = style_counts.most_common(1)[0][0] if style_counts else ""
    body_font_size = float(median(font_sizes)) if font_sizes else None
    blocks = []
    for index, item in enumerate(raw_document.items):
        blocks.append(
            {
                "source_id": item.source_id,
                "order_index": item.order_index,
                "object_kind": item.raw_type,
                "text": item.text,
                "style_features": item.style_features,
                "layout_features": item.layout_features,
                "content_features": item.content_features,
                "relationships": item.relationships,
                "relative_position": round(index / max(len(raw_document.items) - 1, 1), 6),
                "body_style_match": _body_style_match(item, body_style),
                "font_size_ratio_to_body": _font_ratio(item, body_font_size),
            }
        )
    context_windows = []
    for index, block in enumerate(blocks):
        start = max(0, index - context_radius)
        end = min(len(blocks), index + context_radius + 1)
        context_windows.append(
            {
                "source_id": block["source_id"],
                "before": [_context_item(item) for item in blocks[start:index]],
                "after": [_context_item(item) for item in blocks[index + 1 : end]],
            }
        )
    return {
        "schema_version": "feature-report-v1",
        "document_id": raw_document.document_id,
        "document_summary": {
            "block_count": len(blocks),
            "paragraph_count": len(paragraphs),
            "table_count": sum(1 for item in raw_document.items if item.raw_type == "table"),
            "figure_container_count": sum(1 for item in raw_document.items if item.raw_type == "figure_container"),
            "dominant_body_style": body_style,
            "median_font_size_emu": body_font_size,
            "source_sha256": raw_document.source_sha256,
            "text_summary_hash": raw_document.text_summary_hash,
        },
        "blocks": blocks,
        "context_windows": context_windows,
    }


def _body_style_match(item: RawItem, body_style: str) -> bool:
    current = str(item.style_features.get("style_id") or item.style_features.get("style_name") or "")
    return bool(body_style and current == body_style)


def _font_ratio(item: RawItem, body_font_size: float | None) -> float | None:
    current = item.style_features.get("dominant_font_size_emu")
    if body_font_size in {None, 0} or current is None:
        return None
    return round(float(current) / float(body_font_size), 4)


def _context_item(block: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "source_id": block["source_id"],
        "order_index": block["order_index"],
        "object_kind": block["object_kind"],
        "text": block["text"],
    }
