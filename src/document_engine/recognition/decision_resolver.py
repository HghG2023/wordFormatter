from __future__ import annotations

from typing import Any, Dict

from document_engine.contracts.decision import (
    ResolvedDecision,
    StructureDecisionRequest,
    StructureDecisionResponse,
    resolved_payload,
)
from document_engine.contracts.semantic_roles import get_role
from document_engine.tree.caption_binding import score_caption_bindings

from .rule_evidence import evidence_by_source


def resolve_decisions(
    request: StructureDecisionRequest,
    response: StructureDecisionResponse,
    *,
    review_threshold: float = 0.70,
    caption_binding_threshold: float = 0.72,
) -> Dict[str, Any]:
    """Apply source facts and global structure constraints after provider decisions."""

    request.validate()
    response.validate(request)
    evidence = evidence_by_source(request.rule_evidence)
    blocks = {str(block["source_id"]): block for block in request.blocks}
    resolved: list[ResolvedDecision] = []
    audit_log: list[Dict[str, Any]] = []
    heading_stack: list[int] = []

    for decision in sorted(response.decisions, key=lambda item: int(blocks[item.source_id]["order_index"])):
        original = decision.to_dict()
        role = decision.role
        level = decision.level
        confidence = decision.confidence
        repairs: list[Dict[str, Any]] = []
        review_reasons: list[str] = []
        hierarchy_review_required = "heading_hierarchy_review_required" in decision.reason_codes
        block = blocks[decision.source_id]
        hard_role = _hard_fact_role(str(block.get("object_kind")), evidence.get(decision.source_id, []))
        if hard_role and role != hard_role:
            repairs.append(_repair(original, hard_role, None, "hard_source_fact", "Provider role conflicted with a source object fact.", confidence, 1.0))
            role, level, confidence = hard_role, None, 1.0

        explicit_role = _strong_explicit_role(evidence.get(decision.source_id, []))
        if explicit_role and role != explicit_role:
            explicit_level = int(explicit_role.rsplit("_", 1)[-1]) if explicit_role.startswith("heading.level_") else None
            repair_code = (
                "heading_level_repaired"
                if role.startswith("heading.level_") and explicit_role.startswith("heading.level_")
                else "explicit_semantic_pattern_repaired"
            )
            explicit_confidence = max(
                float(item.get("weight", 0.0))
                for item in evidence.get(decision.source_id, [])
                if item.get("supports_role") == explicit_role
            )
            repairs.append(
                _repair(
                    original,
                    explicit_role,
                    explicit_level,
                    repair_code,
                    "A high-confidence explicit heading or caption prefix overrode an inconsistent provider role.",
                    confidence,
                    explicit_confidence,
                )
            )
            role, level, confidence = explicit_role, explicit_level, explicit_confidence

        if role.startswith("heading.level_"):
            proposed = int(level or role.rsplit("_", 1)[-1])
            repaired = proposed
            if not heading_stack and proposed > 1:
                repaired = 1
            elif heading_stack and proposed > heading_stack[-1] + 1:
                repaired = heading_stack[-1] + 1
            if repaired != proposed and not hierarchy_review_required:
                repaired_role = f"heading.level_{repaired}"
                repairs.append(_repair(original, repaired_role, repaired, "heading_level_repaired", "Heading hierarchy was repaired deterministically.", confidence, max(0.0, confidence - 0.05)))
                role, level, confidence = repaired_role, repaired, max(0.0, confidence - 0.05)
            else:
                level = proposed
            while heading_stack and heading_stack[-1] >= int(level):
                heading_stack.pop()
            heading_stack.append(int(level))

        if role.startswith("heading.level_") and confidence < 0.60:
            body_weight = max((float(item.get("weight", 0)) for item in evidence.get(decision.source_id, []) if item.get("supports_role") == "paragraph.normal"), default=0.0)
            if body_weight >= 0.85:
                repairs.append(_repair(original, "paragraph.normal", None, "body_misclassification_guard", "Strong body evidence protected a low-confidence paragraph.", confidence, body_weight))
                role, level, confidence = "paragraph.normal", None, body_weight

        definition = get_role(role)
        if hierarchy_review_required:
            review_reasons.append("heading_hierarchy_inconsistent_after_global_validation")
        if confidence < review_threshold:
            review_reasons.append("confidence_below_review_threshold")
        if definition.requires_review or not definition.implemented:
            review_reasons.append("semantic_role_requires_review")
        resolved_decision = ResolvedDecision(
            source_id=decision.source_id,
            role=role,
            level=level,
            confidence=confidence,
            original_decision=original,
            reason_codes=list(decision.reason_codes),
            repairs=repairs,
            review_required=bool(review_reasons),
            review_reasons=review_reasons,
        )
        resolved.append(resolved_decision)
        for repair in repairs:
            audit_log.append({"source_id": decision.source_id, "status": "repaired", **repair})

    title_candidates = [item for item in resolved if item.role == "document_title"]
    if len(title_candidates) > 1:
        for item in title_candidates:
            item.review_required = True
            item.review_reasons.append("document_title_conflict")
        audit_log.append(
            {
                "code": "TITLE_CONFLICT",
                "status": "review_required",
                "source_ids": [item.source_id for item in title_candidates],
                "message": "Multiple document title decisions require review.",
            }
        )

    bindings = score_caption_bindings(request, resolved, caption_binding_threshold)
    by_id = {item.source_id: item for item in resolved}
    for caption_id, binding in bindings.items():
        item = by_id[caption_id]
        item.caption_binding = binding
        if binding["status"] != "bound":
            item.review_required = True
            reason = "caption_binding_ambiguous" if binding["status"] == "multiple_candidates" else "caption_binding_unresolved"
            item.review_reasons.append(reason)
            audit_log.append(
                {
                    "code": "CAPTION_BINDING_AMBIGUOUS",
                    "status": "review_required",
                    "source_id": caption_id,
                    "binding": binding,
                }
            )
    return resolved_payload(request.request_hash, resolved, audit_log)


def _hard_fact_role(raw_type: str, evidence: list[Dict[str, Any]]) -> str | None:
    mapping = {"table": "table.normal", "figure_container": "figure.container", "unknown": "passthrough", "section_break": "passthrough", "page_break": "passthrough"}
    if any(item.get("hard_constraint") for item in evidence):
        return mapping.get(raw_type)
    return None


def _strong_explicit_role(evidence: list[Dict[str, Any]]) -> str | None:
    candidates = [
        item
        for item in evidence
        if item.get("rule_id") in {"explicit_heading_pattern", "figure_caption_prefix", "table_caption_prefix"}
        and float(item.get("weight", 0.0)) >= 0.95
    ]
    if not candidates:
        return None
    return str(max(candidates, key=lambda item: float(item.get("weight", 0.0))).get("supports_role"))


def _repair(
    original: Dict[str, Any],
    role: str,
    level: int | None,
    code: str,
    reason: str,
    original_confidence: float,
    new_confidence: float,
) -> Dict[str, Any]:
    return {
        "repair_code": code,
        "repair_reason": reason,
        "original_decision": original,
        "resolved_decision": {"role": role, "level": level, "confidence": new_confidence},
        "confidence_delta": round(new_confidence - original_confidence, 4),
    }
