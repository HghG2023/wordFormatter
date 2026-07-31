from __future__ import annotations

import re
from typing import Any, Dict, Iterable

from document_engine.contracts.decision import ResolvedDecision, StructureDecisionRequest


_NUMBER = re.compile(r"\d+(?:[-.．]\d+)*")


def score_caption_bindings(
    request: StructureDecisionRequest,
    decisions: Iterable[ResolvedDecision],
    threshold: float = 0.72,
) -> Dict[str, Dict[str, Any]]:
    """Bind captions with directional, structural, and ambiguity-aware scoring."""

    decision_list = list(decisions)
    block_by_id = {str(block["source_id"]): block for block in request.blocks}
    role_by_id = {decision.source_id: decision.role for decision in decision_list}
    section_by_id = _section_assignments(request.blocks, role_by_id)
    bindings: Dict[str, Dict[str, Any]] = {}
    for caption in decision_list:
        if caption.role not in {"caption.figure", "caption.table"}:
            continue
        asset_roles = {"figure", "figure.container"} if caption.role == "caption.figure" else {"table", "table.normal"}
        caption_block = block_by_id[caption.source_id]
        candidates = []
        for target in decision_list:
            if target.role not in asset_roles:
                continue
            target_block = block_by_id[target.source_id]
            score, factors = _binding_score(caption, caption_block, target, target_block, section_by_id, request.blocks, role_by_id)
            candidates.append({"target_source_id": target.source_id, "score": round(score, 4), "factors": factors})
        candidates.sort(key=lambda item: item["score"], reverse=True)
        if not candidates or candidates[0]["score"] < threshold:
            bindings[caption.source_id] = {"status": "unbound", "confidence": candidates[0]["score"] if candidates else 0.0, "candidates": candidates[:3]}
            continue
        ambiguous = len(candidates) > 1 and candidates[0]["score"] - candidates[1]["score"] < 0.08
        if ambiguous:
            bindings[caption.source_id] = {"status": "multiple_candidates", "confidence": candidates[0]["score"], "candidates": candidates[:3]}
            continue
        status = "bound" if candidates[0]["score"] >= max(threshold, 0.8) else "low_confidence"
        bindings[caption.source_id] = {
            "status": status,
            "target_source_id": candidates[0]["target_source_id"],
            "confidence": candidates[0]["score"],
            "candidates": candidates[:3],
        }
    return bindings


def _binding_score(
    caption: ResolvedDecision,
    caption_block: Dict[str, Any],
    target: ResolvedDecision,
    target_block: Dict[str, Any],
    sections: Dict[str, str],
    blocks: list[Dict[str, Any]],
    roles: Dict[str, str],
) -> tuple[float, list[str]]:
    caption_order = int(caption_block["order_index"])
    target_order = int(target_block["order_index"])
    distance = abs(caption_order - target_order)
    factors = ["object_type_match"]
    score = 0.30
    if distance == 1:
        score += 0.30
        factors.append("adjacent")
    elif distance == 2:
        score += 0.18
        factors.append("nearby")
    elif distance <= 4:
        score += 0.08
    expected_direction = target_order < caption_order if caption.role == "caption.figure" else caption_order < target_order
    if expected_direction:
        score += 0.20
        factors.append("preferred_direction")
    if sections.get(caption.source_id) == sections.get(target.source_id):
        score += 0.12
        factors.append("same_section")
    lower = min(caption_order, target_order)
    upper = max(caption_order, target_order)
    same_kind_between = any(
        lower < int(block["order_index"]) < upper and roles.get(str(block["source_id"])) in ({"figure", "figure.container"} if caption.role == "caption.figure" else {"table", "table.normal"})
        for block in blocks
    )
    if not same_kind_between:
        score += 0.08
        factors.append("no_intervening_asset")
    suggestion = (caption.original_decision.get("binding_suggestion") or {}).get("target_source_id")
    if suggestion == target.source_id:
        score += 0.12
        factors.append("provider_suggestion")
    caption_number = _NUMBER.search(str(caption_block.get("text", "")))
    target_number = _NUMBER.search(str(target_block.get("text", "")))
    if caption_number and target_number and caption_number.group(0).replace("．", ".") == target_number.group(0).replace("．", "."):
        score += 0.08
        factors.append("number_match")
    return min(score, 1.0), factors


def _section_assignments(blocks: list[Dict[str, Any]], roles: Dict[str, str]) -> Dict[str, str]:
    current = "document"
    sections: Dict[str, str] = {}
    for block in sorted(blocks, key=lambda item: int(item["order_index"])):
        source_id = str(block["source_id"])
        if roles.get(source_id, "").startswith("heading.level_"):
            current = source_id
        sections[source_id] = current
    return sections
