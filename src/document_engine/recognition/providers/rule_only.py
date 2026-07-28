from __future__ import annotations

from typing import Any, Dict

from document_engine.contracts.decision import (
    DecisionProviderInfo,
    StructureDecision,
    StructureDecisionRequest,
    StructureDecisionResponse,
)


class RuleOnlyDecisionProvider:
    """Deterministic offline baseline built solely from explainable evidence."""

    provider_type = "rule-only"

    def decide(self, request: StructureDecisionRequest) -> StructureDecisionResponse:
        request.validate()
        indexed: Dict[str, list[Dict[str, Any]]] = {}
        for evidence in request.rule_evidence:
            indexed.setdefault(str(evidence.get("source_id")), []).append(evidence)
        decisions = [self._decide_block(block, indexed.get(str(block["source_id"]), [])) for block in request.blocks]
        response = StructureDecisionResponse(
            request_hash=request.request_hash,
            provider=DecisionProviderInfo(self.provider_type, model="deterministic-rules", provider_version="1"),
            decisions=decisions,
        )
        response.validate(request)
        return response

    def _decide_block(self, block: Dict[str, Any], evidence: list[Dict[str, Any]]) -> StructureDecision:
        source_id = str(block["source_id"])
        allowed = set(block.get("allowed_roles", []))
        ordered = sorted(evidence, key=lambda item: (bool(item.get("hard_constraint")), float(item.get("weight", 0))), reverse=True)
        hard = next((item for item in ordered if item.get("hard_constraint") and item.get("supports_role") in allowed), None)
        selected = hard
        if selected is None:
            reserved = next(
                (
                    item
                    for item in ordered
                    if item.get("rule_id") == "reserved_semantic_marker" and item.get("supports_role") in allowed
                ),
                None,
            )
            caption = next((item for item in ordered if str(item.get("supports_role", "")).startswith("caption.") and item.get("supports_role") in allowed), None)
            heading = next((item for item in ordered if str(item.get("supports_role", "")).startswith("heading.level_") and item.get("supports_role") in allowed and float(item.get("weight", 0)) >= 0.8), None)
            explicit_heading = next(
                (item for item in ordered if item.get("rule_id") == "explicit_heading_pattern" and item.get("supports_role") in allowed),
                None,
            )
            title_evidence = [item for item in ordered if item.get("supports_role") == "document_title"]
            strong_title = None
            if len(title_evidence) >= 3:
                strong_title = dict(max(title_evidence, key=lambda item: float(item.get("weight", 0))))
                strongest = float(strong_title.get("weight", 0))
                strong_title["weight"] = min(0.92, strongest + 0.08 * (len(title_evidence) - 1))
            selected = reserved or caption or explicit_heading or strong_title or heading
        if selected is None:
            body = next((item for item in ordered if item.get("supports_role") == "paragraph.normal"), None)
            selected = body or {"supports_role": "paragraph.normal", "weight": 0.65, "rule_id": "rule_default_body"}

        role = str(selected["supports_role"])
        if role not in allowed:
            role = "passthrough" if "passthrough" in allowed else sorted(allowed)[0]
        level = int(role.rsplit("_", 1)[-1]) if role.startswith("heading.level_") else None
        reasons = [
            str(item.get("rule_id"))
            for item in ordered
            if item.get("supports_role") == role
        ][:5] or [str(selected.get("rule_id", "rule_default"))]
        return StructureDecision(
            source_id=source_id,
            role=role,
            level=level,
            confidence=float(selected.get("weight", 0.65)),
            reason_codes=reasons,
        )
