from __future__ import annotations

import time
from typing import Any, Callable, Dict

from document_engine.contracts.source_reference import source_id_of
from document_engine.renderer.operation_executor import OperationResult


def execute_safely(operation: Dict[str, Any], callback: Callable[[], tuple[Any, Dict[str, Any], list[Dict[str, Any]]]]) -> OperationResult:
    started = time.perf_counter()
    refs = list(operation.get("source_refs", []))
    result = OperationResult(
        operation_id=str(operation.get("operation_id", "")),
        node_id=operation.get("node_id"),
        source_id=str(operation.get("source_id") or (source_id_of(refs[0]) if refs else "")),
        operation=str(operation.get("operation", "")),
        requested_value=operation.get("value"),
        actual_value=None,
        status="failed",
        expected_effects=dict(operation.get("expected_effects", {})),
        idempotency_key=str(operation.get("idempotency_key", "")),
        origin_intent_id=str(operation.get("origin_intent_id", "")),
        evidence=[],
    )
    try:
        actual, effects, evidence = callback()
        result.actual_value = actual
        result.actual_effects = effects
        result.evidence = evidence
        result.status = "success"
    except Exception as exc:
        result.status = "failed" if operation.get("critical", True) else "review_required"
        result.message = str(exc)
        result.error_code = getattr(exc, "code", "RENDER_OPERATION_FAILED")
        details = getattr(exc, "details", None)
        result.evidence = [{"kind": "error", "error_type": type(exc).__name__, "details": details or {}}]
    result.duration_ms = round((time.perf_counter() - started) * 1000, 3)
    return result


def first_source_ref(operation: Dict[str, Any]) -> Any:
    refs = list(operation.get("source_refs", []))
    if not refs:
        raise ValueError(f"Operation {operation.get('operation_id')} has no source reference")
    return refs[0]
