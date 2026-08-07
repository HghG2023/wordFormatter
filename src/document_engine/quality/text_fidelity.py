from __future__ import annotations

from pathlib import Path
from typing import Any

from document_engine.refinement.micro_typography.analyzer import MicroTypographyAnalyzer
from document_engine.refinement.micro_typography.contracts import MicroTypographyAnalysis, MicroTypographyPlan


def validate_text_fidelity(
    before: MicroTypographyAnalysis,
    output_docx: str | Path,
    plan: MicroTypographyPlan,
    config: dict[str, Any],
) -> tuple[dict[str, Any], MicroTypographyAnalysis]:
    after = MicroTypographyAnalyzer(config).analyze(output_docx)
    manifest_exact = all(change.business_content_invariant for change in plan.exact_change_manifest)
    business_ok = before.business_content_hash == after.business_content_hash
    report = {
        "schema_version": "text-fidelity-report-v2",
        "status": "passed" if business_ok and manifest_exact else "failed",
        "source_sha256": before.source_sha256,
        "output_sha256": after.source_sha256,
        "before_exact_visible_text_hash": before.exact_visible_text_hash,
        "after_exact_visible_text_hash": after.exact_visible_text_hash,
        "before_business_content_hash": before.business_content_hash,
        "after_business_content_hash": after.business_content_hash,
        "business_content_invariant": business_ok,
        "authorized_change_count": len(plan.exact_change_manifest),
        "exact_change_manifest_complete": manifest_exact,
    }
    return report, after
