from __future__ import annotations

from typing import Any

from document_engine.refinement.micro_typography.contracts import MicroTypographyAnalysis, MicroTypographyPlan


def validate_cleanup_integrity(
    before: MicroTypographyAnalysis,
    after: MicroTypographyAnalysis,
    plan: MicroTypographyPlan,
    execution_results: list[dict[str, Any]],
) -> dict[str, Any]:
    successful_deletions = sum(
        1 for item in execution_results
        if item.get("operation") == "cleanup.delete_safe_empty_paragraph" and item.get("status") == "success" and item.get("actual_effects", {}).get("paragraph_delta") == -1
    )
    actual_delta = len(after.paragraphs) - len(before.paragraphs)
    expected_delta = int(plan.expected_paragraph_delta)
    passed = actual_delta == expected_delta == -successful_deletions
    return {
        "schema_version": "cleanup-integrity-report-v2",
        "status": "passed" if passed else "failed",
        "expected_paragraph_delta": expected_delta,
        "actual_paragraph_delta": actual_delta,
        "successful_deletion_count": successful_deletions,
        "planned_text_change_count": len(plan.exact_change_manifest),
        "failed_operation_ids": [item.get("operation_id") for item in execution_results if item.get("status") not in {"success", "review_required"}],
    }
