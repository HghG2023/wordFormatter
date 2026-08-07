from __future__ import annotations

from typing import Any, Dict

from document_engine.contracts.source_reference import SourceReference, ensure_unique_source_ids

from .schema import RAW_DOCUMENT_SCHEMA_VERSION, RawDocument


SUPPORTED_RAW_TYPES = {
    "paragraph",
    "table",
    "figure_container",
    "unknown",
    "section_break",
    "page_break",
}


def validate_raw_document(raw_document: RawDocument) -> list[Dict[str, Any]]:
    """Validate order, source references, facts, and schema without mutation."""

    issues: list[Dict[str, Any]] = []
    if raw_document.version != RAW_DOCUMENT_SCHEMA_VERSION:
        issues.append({"code": "raw_schema_version_invalid", "expected": RAW_DOCUMENT_SCHEMA_VERSION})
    if raw_document.source_format == "docx":
        for field_name in ("document_id", "source_sha256", "text_summary_hash"):
            if not getattr(raw_document, field_name):
                issues.append({"code": "raw_document_field_missing", "field": field_name})
    source_refs = [item.source_ref for item in raw_document.items]
    for duplicate in ensure_unique_source_ids(source_refs):
        issues.append({"code": "duplicate_source_id", "source_id": duplicate})
    orders = [item.order_index for item in raw_document.items]
    if orders != sorted(orders) or len(orders) != len(set(orders)):
        issues.append({"code": "raw_order_invalid", "orders": orders})
    for item in raw_document.items:
        if item.raw_type not in SUPPORTED_RAW_TYPES:
            issues.append({"code": "raw_type_unregistered", "source_id": item.source_id, "raw_type": item.raw_type})
        if raw_document.source_format == "docx" and not isinstance(item.source_ref, SourceReference):
            issues.append({"code": "structured_source_ref_required", "source_id": item.source_id})
        if item.order_index < 0:
            issues.append({"code": "raw_order_missing", "source_id": item.source_id})
    return issues
