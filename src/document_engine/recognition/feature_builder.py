from __future__ import annotations

from collections import Counter
from statistics import median
from typing import Any, Dict

from document_engine.raw.schema import RawDocument, RawItem


def build_feature_report(raw_document: RawDocument, context_radius: int = 2) -> Dict[str, Any]:
    """Build deterministic document-level features and bounded context windows."""

    paragraphs = [item for item in raw_document.items if item.raw_type in {"paragraph", "figure_container"}]
    style_tokens = _style_tokens(raw_document)
    style_counts = Counter(
        style_tokens[item.source_id]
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
        style_token = style_tokens[item.source_id]
        blocks.append(
            {
                "source_id": item.source_id,
                "order_index": item.order_index,
                "object_kind": item.raw_type,
                "text": item.text,
                "style_features": _semantic_style_features(item, style_token),
                "layout_features": item.layout_features,
                "content_features": item.content_features,
                "relationships": item.relationships,
                "relative_position": round(index / max(len(raw_document.items) - 1, 1), 6),
                "body_style_match": bool(body_style and style_token == body_style),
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
            "style_identity_redacted": True,
            "median_font_size_emu": body_font_size,
            "source_sha256": raw_document.source_sha256,
            "text_summary_hash": raw_document.text_summary_hash,
        },
        "blocks": blocks,
        "context_windows": context_windows,
    }


def _style_tokens(raw_document: RawDocument) -> Dict[str, str]:
    by_identity: Dict[tuple[str, str], str] = {}
    output: Dict[str, str] = {}
    for item in raw_document.items:
        identity = (
            str(item.style_features.get("style_id") or ""),
            str(item.style_features.get("style_name") or ""),
        )
        if identity not in by_identity:
            by_identity[identity] = f"style_{len(by_identity) + 1:04d}"
        output[item.source_id] = by_identity[identity]
    return output


def _semantic_style_features(item: RawItem, style_token: str) -> Dict[str, Any]:
    """Expose formatting facts without leaking semantic-looking style names."""

    sanitized = {
        key: value
        for key, value in item.style_features.items()
        if key not in {"style_id", "style_name"}
    }
    sanitized["style_token"] = style_token
    return sanitized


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
