from __future__ import annotations

import traceback
from pathlib import Path
from typing import Any, Dict

from document_engine.contracts.decision import StructureDecisionRequest
from document_engine.contracts.job_manifest import EngineConfig
from document_engine.recognition.providers.base import StructureDecisionProvider
from document_engine.recognition.providers.composite_provider import CompositeDecisionProvider
from document_engine.recognition.providers.file_provider import FileDecisionProvider
from document_engine.recognition.providers.openai_compatible_provider import OpenAICompatibleProvider, normalize_provider_type
from document_engine.recognition.providers.rule_only import RuleOnlyDecisionProvider
from document_engine.recognition.providers.deepseek_provider import DeepSeekHybridDecisionProvider
from document_engine.recognition.heading_hierarchy import review_heading_hierarchy
from document_engine.utils.errors import DocumentEngineError
from document_engine.utils.file_utils import timestamped_run_dir
from document_engine.utils.json_io import from_json_file
from document_engine.utils.json_io import to_json_file
from document_engine.utils.redaction import redact_payload, redact_text

from .compile import compile_workspace
from .prepare import prepare_document
from .events import append_workflow_event
from .heartbeat import WorkflowHeartbeat


def process_document(
    input_path: str | Path,
    template: str | Path | None,
    output_root: str | Path,
    *,
    config: EngineConfig | None = None,
    template_type: str = "auto",
    template_repository: str | Path = "template_repository",
    provider: StructureDecisionProvider | None = None,
    provider_config: Dict[str, Any] | None = None,
    decision_response_path: str | Path | None = None,
) -> Dict[str, Any]:
    """Run prepare, provider decision, and replayable compile as one workflow."""

    workspace = timestamped_run_dir(output_root, input_path)
    effective = config or EngineConfig()
    heartbeat: WorkflowHeartbeat | None = None
    try:
        effective.validate()
        selected = provider or _provider_for(
            effective,
            provider_config or {},
            decision_response_path,
            event_sink=lambda entry: _append_event_payload(workspace, entry),
        )
        template_provider = selected if effective.recognition_mode != "external-file" else RuleOnlyDecisionProvider()
        prepared = prepare_document(
            input_path,
            template,
            workspace,
            config=effective,
            template_type=template_type,
            template_repository=template_repository,
            require_empty_workspace=True,
            template_decision_provider=template_provider,
        )
        heartbeat = WorkflowHeartbeat(workspace, budget_seconds=500, interval_seconds=15)
        heartbeat.start()
        _append_event(workspace, "workflow", "workflow_started", "started")
        request = StructureDecisionRequest.from_dict(from_json_file(prepared["decision_request"]), validate=True)
        _append_audit(workspace, {"stage": "provider", "status": "started", "provider_type": getattr(selected, "provider_type", type(selected).__name__)})
        response = selected.decide(request)
        hierarchy_provider = None if getattr(selected, "provider_type", "") in {"rule-only", "external-file"} else selected
        response, hierarchy_report = review_heading_hierarchy(
            request,
            response,
            provider=hierarchy_provider,
        )
        to_json_file(hierarchy_report, Path(prepared["artifacts"]["heading_hierarchy_report"]))
        _append_audit(
            workspace,
            {
                "stage": "heading_hierarchy",
                "status": hierarchy_report["status"],
                "heading_count": hierarchy_report["heading_count"],
                "issue_count": hierarchy_report["issue_count"],
                "ai_review_status": hierarchy_report["ai_review"]["status"],
            },
        )
        _append_audit(
            workspace,
            {
                "stage": "provider",
                "status": "success",
                "provider_type": response.provider.provider_type,
                "model": response.provider.model,
                "warning_count": len(response.warnings),
            },
        )
        result = compile_workspace(workspace, response=response)
        result.setdefault("artifacts", {})["workflow_events"] = str(workspace / "workflow_events.jsonl")
        _append_event(workspace, "workflow", "workflow_completed", result.get("status", "unknown"))
        to_json_file(result, workspace / "run_result.json")
        return result
    except Exception as exc:
        error = exc if isinstance(exc, DocumentEngineError) else DocumentEngineError(
            "Workflow failed before compilation completed.",
            code="VALIDATION_ERROR",
            category="engine",
            details={"error_type": type(exc).__name__, "message": str(exc)},
        )
        _append_audit(workspace, {"stage": "workflow", "status": "failed", **error.to_dict()})
        _append_event(
            workspace,
            "workflow",
            "workflow_failed",
            "blocked" if error.blocking else "failed",
            error_type=type(exc).__name__,
            error_code=error.code,
        )
        failure_path = workspace / "failure_report.json"
        to_json_file(
            {
                "schema_version": "failure-report-v1",
                "status": "blocked" if error.blocking else "failed",
                "error": redact_payload(error.to_dict()),
                "exception_chain": _redacted_traceback(exc),
            },
            failure_path,
        )
        result_path = workspace / "run_result.json"
        existing = from_json_file(result_path) if result_path.exists() else {}
        result = {
            **existing,
            "schema_version": "run-result-v2",
            "status": "blocked" if error.blocking else "failed",
            "output_docx": existing.get("output_docx"),
            "error": redact_payload(error.to_dict()),
            "artifacts": {
                **dict(existing.get("artifacts", {})),
                "audit_log": str(workspace / "audit_log.json"),
                "workflow_events": str(workspace / "workflow_events.jsonl"),
                "failure_report": str(failure_path),
                "run_result": str(result_path),
            },
        }
        to_json_file(result, result_path)
        return result
    finally:
        if heartbeat is not None:
            heartbeat.stop()


def _provider_for(
    config: EngineConfig,
    provider_config: Dict[str, Any],
    decision_response_path: str | Path | None,
    *,
    event_sink=None,
) -> StructureDecisionProvider:
    if config.recognition_mode == "rules-only":
        return RuleOnlyDecisionProvider()
    if config.recognition_mode == "external-file":
        if decision_response_path is None:
            raise DocumentEngineError("external-file mode requires a decision response path.", code="AI_PROVIDER_UNAVAILABLE", category="provider")
        return FileDecisionProvider(decision_response_path)
    if config.provider_type == "rule-only":
        raise DocumentEngineError(
            "Hybrid mode requires a real semantic provider; rule-only cannot impersonate AI.",
            code="AI_PROVIDER_UNAVAILABLE",
            category="provider",
        )
    provider_type = normalize_provider_type(config.provider_type)
    if provider_type not in {"openai", "dashscope", "openai-compatible", "deepseek"}:
        raise DocumentEngineError(f"Unsupported provider type: {config.provider_type}", code="AI_PROVIDER_UNAVAILABLE", category="provider")
    if provider_type == "deepseek":
        return DeepSeekHybridDecisionProvider.from_config(provider_config, event_sink=event_sink)
    primary = OpenAICompatibleProvider.from_config(provider_type, provider_config, event_sink=event_sink)
    if config.recognition_mode == "hybrid-permissive":
        return CompositeDecisionProvider(primary, fallback=RuleOnlyDecisionProvider(), permissive_fallback=True)
    return primary


def _append_audit(workspace: Path, entry: Dict[str, Any]) -> None:
    path = workspace / "audit_log.json"
    payload: Dict[str, Any] = {"schema_version": "audit-log-v3", "entries": []}
    if path.exists():
        try:
            payload = dict(from_json_file(path))
        except (OSError, ValueError, TypeError):
            pass
    payload["schema_version"] = "audit-log-v3"
    payload.setdefault("entries", []).append(entry)
    to_json_file(payload, path)


def _append_event(workspace: Path, stage: str, event: str, status: str, **details: Any) -> None:
    _append_event_payload(workspace, {"stage": stage, "event": event, "status": status, **details})


def _append_event_payload(workspace: Path, entry: Dict[str, Any]) -> None:
    append_workflow_event(workspace, entry)


def _redacted_traceback(exc: BaseException) -> list[str]:
    lines = traceback.format_exception(type(exc), exc, exc.__traceback__)
    return [redact_text(line).rstrip() for line in lines]
