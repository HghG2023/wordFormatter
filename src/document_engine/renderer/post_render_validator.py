from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from document_engine.quality.content_integrity import compare_content_integrity
from document_engine.refinement.contracts import RefinementPlan


def validate_post_render(
    source_docx: str | Path,
    output_docx: str | Path,
    *,
    refinement_plan: RefinementPlan | None = None,
) -> Dict[str, Any]:
    """Run the non-COM integrity gate after every in-place compilation."""

    if refinement_plan and refinement_plan.intents:
        from document_engine.quality.refinement_integrity import compare_refinement_integrity

        return compare_refinement_integrity(source_docx, output_docx, refinement_plan)
    return compare_content_integrity(source_docx, output_docx)
