from __future__ import annotations

from typing import Any

from document_engine.application.service import FormattingService


def execute(root: str, provider_config: dict[str, Any], action: str, job_id: str, kwargs: dict[str, Any]) -> dict[str, Any]:
    """Process-pool entry point. No Web request or secret is serialized."""

    service = FormattingService(root, provider_config=provider_config)
    try:
        method = getattr(service, action)
        return method(job_id, **kwargs)
    except Exception as exc:
        current = service.store.get_job(job_id)
        if current["stage"] == "cancel_requested":
            service.store.update_job(
                job_id, stage="cancelled", pipeline_status="blocked", release_status="not_ready",
                error_json={"code": "JOB_CANCELLED"},
            )
            service.store.append_event(job_id, {"stage": "job", "event": "cancelled", "status": "blocked"})
        else:
            error = {"code": getattr(exc, "code", "WORKER_FAILED"), "error_type": type(exc).__name__}
            service.store.update_job(
                job_id, stage="failed", pipeline_status="failed", release_status="not_ready", error_json=error,
            )
            service.store.append_event(job_id, {
                "stage": action, "event": "worker_failed", "status": "failed", "error_type": type(exc).__name__,
            })
        return service.get_job(job_id, owner_session=kwargs.get("owner_session"))
