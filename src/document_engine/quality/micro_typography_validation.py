from __future__ import annotations

from typing import Any

from document_engine.refinement.micro_typography.contracts import MicroTypographyPlan


def validate_micro_typography_plan(plan: MicroTypographyPlan) -> dict[str, Any]:
    issues: list[dict[str, Any]] = []
    ids = {str(item.get("intent_id", "")) for item in plan.intents}
    if "" in ids or len(ids) != len(plan.intents):
        issues.append({"code": "intent_id_invalid"})
    for intent in plan.intents:
        missing = set(intent.get("depends_on", [])) - ids
        if missing:
            issues.append({"code": "dependency_missing", "intent_id": intent.get("intent_id"), "missing": sorted(missing)})
        if intent.get("action") == "cleanup.replace_text_span_exact":
            value = dict(intent.get("value", {}))
            if "expected_text" not in value or "text" not in value:
                issues.append({"code": "exact_change_contract_missing", "intent_id": intent.get("intent_id")})
        if intent.get("action") == "cleanup.delete_safe_empty_paragraph" and int(intent.get("expected_effects", {}).get("paragraph_delta", 0)) != -1:
            issues.append({"code": "paragraph_delta_missing", "intent_id": intent.get("intent_id")})
    return {"schema_version": "micro-typography-plan-validation-v2", "status": "passed" if not issues else "failed", "issues": issues}
