from __future__ import annotations

from typing import Any, Dict

from document_engine.contracts.decision import StructureDecisionRequest, StructureDecisionResponse
from document_engine.contracts.semantic_roles import ROLE_REGISTRY, allowed_roles_for
from document_engine.raw.schema import RawDocument

from .providers.base import StructureDecisionProvider
from .rule_evidence import evidence_by_source


def build_decision_request(
    raw_document: RawDocument,
    feature_report: Dict[str, Any],
    rule_evidence: Dict[str, Any],
) -> StructureDecisionRequest:
    """Build and hash the complete, provider-neutral semantic request."""

    indexed_evidence = evidence_by_source(rule_evidence)
    raw_by_id = {item.source_id: item for item in raw_document.items}
    blocks = []
    for feature in feature_report.get("blocks", []):
        source_id = str(feature["source_id"])
        raw_item = raw_by_id[source_id]
        allowed = allowed_roles_for(raw_item.raw_type)
        block_evidence = indexed_evidence.get(source_id, [])
        hard_fact = any(bool(item.get("hard_constraint")) for item in block_evidence)
        blocks.append(
            {
                "source_id": source_id,
                "order_index": raw_item.order_index,
                "text": raw_item.text,
                "object_kind": raw_item.raw_type,
                "style_features": dict(feature.get("style_features", {})),
                "layout_features": dict(feature.get("layout_features", {})),
                "content_features": dict(feature.get("content_features", {})),
                "allowed_roles": allowed,
                "heading_level_candidates": sorted(
                    {
                        int(item["suggested_level"])
                        for item in block_evidence
                        if item.get("suggested_level") is not None
                    }
                ),
                "hard_fact": hard_fact,
                "must_decide": True,
                "can_passthrough": "passthrough" in allowed,
            }
        )
    request = StructureDecisionRequest(
        document_id=raw_document.document_id or raw_document.source_sha256,
        document_summary=dict(feature_report.get("document_summary", {})),
        allowed_roles=list(ROLE_REGISTRY),
        blocks=blocks,
        context_windows=[dict(item) for item in feature_report.get("context_windows", [])],
        rule_evidence=[dict(item) for item in rule_evidence.get("evidence", [])],
        constraints={
            "document_title_max_count": 1,
            "heading_level_min": 1,
            "heading_level_max": 6,
            "preserve_text": True,
            "hard_fact_roles": {
                "table": ["table", "table.normal"],
                "figure_container": ["figure", "figure.container"],
                "unknown": ["unknown", "passthrough"],
                "section_break": ["section_break", "passthrough", "unknown"],
            },
        },
    ).finalize()
    request.validate()
    return request


def decide_structure(
    request: StructureDecisionRequest,
    provider: StructureDecisionProvider,
) -> StructureDecisionResponse:
    """Invoke a replaceable provider and enforce its neutral response contract."""

    response = provider.decide(request)
    response.validate(request)
    return response
