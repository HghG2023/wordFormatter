from __future__ import annotations

from typing import Any


def layout_convergence_report(*, backend: str, iterations: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    values = list(iterations or [])
    available = backend not in {"", "none", "not_available"}
    converged = available and (len(values) <= 1 or values[-1].get("page_count") == values[-2].get("page_count"))
    return {
        "schema_version": "layout-convergence-report-v2",
        "status": "passed" if converged else "not_available" if not available else "review_required",
        "visual_validation": "available" if available else "not_available",
        "backend": backend or "not_available",
        "iterations": values,
        "converged": converged,
    }
