from __future__ import annotations

import time
from pathlib import Path, PurePosixPath
from typing import Any, Dict

from document_engine.contracts.decision import StructureDecisionRequest, StructureDecisionResponse
from document_engine.contracts.job_manifest import JobManifest
from document_engine.quality.checker import QualityChecker
from document_engine.quality.report import write_quality_report
from document_engine.raw.serializer import load_raw_document
from document_engine.recognition.decision_resolver import resolve_decisions
from document_engine.recognition.providers.file_provider import FileDecisionProvider
from document_engine.render_tree.builder import build_render_tree
from document_engine.render_tree.serializer import save_render_tree
from document_engine.render_tree.validator import validate_render_tree
from document_engine.renderer.docx_inplace_compiler import DocxInPlaceCompiler
from document_engine.template.profile import TemplateBundle, TemplateProfile
from document_engine.template.style_binding_resolver import StyleBindingResolver
from document_engine.template.style_catalog import StyleCatalog
from document_engine.template_style.anchor_mapping import StyleAnchorMapping
from document_engine.tree.builder import build_document_tree
from document_engine.tree.serializer import save_document_tree
from document_engine.tree.validator import validate_document_tree
from document_engine.utils.errors import DocumentEngineError, TemplateBindingError
from document_engine.utils.json_io import from_json_file, to_json_file


def compile_workspace(
    workspace: str | Path,
    *,
    decision_response_path: str | Path | None = None,
    response: StructureDecisionResponse | None = None,
) -> Dict[str, Any]:
    """Compile a prepared workspace without making another AI/provider call."""

    root = Path(workspace).resolve()
    try:
        manifest = JobManifest.from_dict(from_json_file(root / "job_manifest.json"))
        manifest.config.validate()
    except Exception as exc:
        error = exc if isinstance(exc, DocumentEngineError) else DocumentEngineError(
            "Prepared workspace is missing or invalid.",
            code="WORKSPACE_INVALID",
            category="workspace",
            details={"workspace": str(root), "error_type": type(exc).__name__, "message": str(exc)},
        )
        try:
            root.mkdir(parents=True, exist_ok=True)
            audit_path = root / "audit_log.json"
            entries = _existing_audit_entries(audit_path)
            entries.append({"stage": "compile", "status": "blocked", **error.to_dict()})
            result = {
                "schema_version": "run-result-v2",
                "status": "blocked",
                "output_docx": None,
                "error": error.to_dict(),
                "artifacts": {"audit_log": str(audit_path), "run_result": str(root / "run_result.json")},
            }
            to_json_file({"schema_version": "audit-log-v3", "entries": entries}, audit_path)
            to_json_file(result, root / "run_result.json")
            return result
        except OSError:
            return {
                "schema_version": "run-result-v2",
                "status": "blocked",
                "output_docx": None,
                "error": error.to_dict(),
                "artifacts": {},
            }
    artifacts = manifest.artifacts
    audit_log = _existing_audit_entries(_artifact(root, artifacts, "audit_log"))
    audit_log.append({"stage": "compile", "status": "started"})
    timings: Dict[str, float] = {}
    try:
        raw_document = load_raw_document(_artifact(root, artifacts, "raw_document"))
        request = StructureDecisionRequest.from_dict(from_json_file(_artifact(root, artifacts, "decision_request")), validate=True)
        if response is None:
            if decision_response_path is None:
                decision_response_path = _artifact(root, artifacts, "decision_response")
            response = FileDecisionProvider(decision_response_path).decide(request)
        else:
            response.validate(request)
        to_json_file(response.to_dict(), _artifact(root, artifacts, "decision_response"))
        audit_log.append(
            {
                "stage": "decision_response",
                "status": "success",
                "artifact": artifacts["decision_response"],
                "provider_type": response.provider.provider_type,
                "model": response.provider.model,
            }
        )

        started = time.perf_counter()
        resolved = resolve_decisions(
            request,
            response,
            review_threshold=manifest.config.review_threshold,
            caption_binding_threshold=manifest.config.caption_binding_threshold,
        )
        timings["resolver_ms"] = _elapsed_ms(started)
        to_json_file(resolved, _artifact(root, artifacts, "resolved_decisions"))
        audit_log.extend({"stage": "provider", "status": "warning", **item} for item in response.warnings)
        audit_log.extend({"stage": "resolver", **item} for item in resolved.get("audit_log", []))
        audit_log.append(
            {
                "stage": "resolver",
                "status": "success",
                "artifact": artifacts["resolved_decisions"],
                "decision_count": len(resolved.get("decisions", [])),
                "required_review_count": resolved.get("required_review_count", 0),
                "duration_ms": timings["resolver_ms"],
            }
        )

        started = time.perf_counter()
        tree = build_document_tree(resolved, raw_document)
        timings["tree_ms"] = _elapsed_ms(started)
        tree_issues = validate_document_tree(tree)
        tree_validation = {"schema_version": "tree-validation-report-v1", "valid": not tree_issues, "issues": tree_issues}
        save_document_tree(tree, _artifact(root, artifacts, "tree"))
        to_json_file(tree_validation, _artifact(root, artifacts, "tree_validation_report"))
        if tree_issues:
            raise DocumentEngineError("DocumentTree failed validation.", code="HEADING_HIERARCHY_INVALID", category="structure", details={"issues": tree_issues})
        audit_log.append(
            {
                "stage": "document_tree",
                "status": "success",
                "artifact": artifacts["tree"],
                "node_count": len(tree.nodes),
                "duration_ms": timings["tree_ms"],
            }
        )

        bundle = _load_template_snapshot(root, manifest)
        catalog = StyleCatalog.from_dict(from_json_file(_artifact(root, artifacts, "style_catalog")))
        style_bindings = StyleBindingResolver().resolve(
            tree,
            bundle.profile,
            catalog,
            anchor_mapping=bundle.anchor_mapping,
            strict=False,
        )
        to_json_file(style_bindings, _artifact(root, artifacts, "style_bindings"))
        if style_bindings.get("status") != "valid":
            raise TemplateBindingError(
                "Template cannot bind every required semantic role. Rebuild legacy template packages with build-template --force.",
                details={"issues": style_bindings.get("issues", []), "template_uid": bundle.template_uid},
            )
        audit_log.append(
            {
                "stage": "style_binding",
                "status": "success",
                "artifact": artifacts["style_bindings"],
                "required_role_count": style_bindings.get("required_role_count", 0),
                "bound_role_count": style_bindings.get("bound_role_count", 0),
            }
        )

        started = time.perf_counter()
        render_tree = build_render_tree(
            tree,
            bundle.profile,
            style_bindings=style_bindings,
            preserve_text=manifest.config.preserve_text,
            rewrite_numbering=manifest.config.rewrite_numbering,
            direct_formatting_policy=manifest.config.direct_formatting_policy,
        )
        timings["render_tree_ms"] = _elapsed_ms(started)
        capability_report = render_tree.config.get("capability_report", {})
        unsupported_features = capability_report.get("unsupported_requested_features", [])
        if unsupported_features and manifest.config.strictness == "strict":
            raise DocumentEngineError(
                "Template requests features that have no executable backend.",
                code="UNSUPPORTED_PROFILE_FEATURE",
                category="template",
                details={"features": unsupported_features},
            )
        render_issues = validate_render_tree(render_tree)
        if render_issues:
            raise DocumentEngineError("RenderTree failed validation.", code="RENDER_OPERATION_FAILED", category="render", details={"issues": render_issues})
        save_render_tree(render_tree, _artifact(root, artifacts, "render"))
        audit_log.append(
            {
                "stage": "render_tree",
                "status": "success",
                "artifact": artifacts["render"],
                "node_count": len(render_tree.nodes),
                "operation_count": sum(len(node.operations) for node in render_tree.nodes.values()),
                "duration_ms": timings["render_tree_ms"],
                "capability_report": capability_report,
            }
        )

        started = time.perf_counter()
        render_report = DocxInPlaceCompiler().compile(
            render_tree,
            raw_document,
            _safe_workspace_path(root, manifest.input_path),
            _artifact(root, artifacts, "styled_docx"),
            template_bundle=bundle,
            style_bindings=style_bindings,
            style_conflict_policy=manifest.config.style_conflict_policy,
        )
        timings["docx_compile_ms"] = _elapsed_ms(started)
        to_json_file(render_report, _artifact(root, artifacts, "render_report"))
        to_json_file(render_report.get("style_import", {}), _artifact(root, artifacts, "style_import_report"))
        integrity = render_report.get("content_integrity", {})
        to_json_file(integrity, _artifact(root, artifacts, "content_integrity_report"))
        audit_log.append(
            {
                "stage": "render",
                "status": render_report.get("status"),
                "artifact": artifacts["styled_docx"],
                "duration_ms": timings["docx_compile_ms"],
            }
        )

        quality_report = QualityChecker().check(tree, render_tree, bundle.profile, resolved, render_report)
        if resolved.get("required_review_count", 0):
            quality_report["status"] = "review_required" if quality_report["status"] == "passed" else quality_report["status"]
            quality_report["metrics"]["required_review_count"] = resolved["required_review_count"]
        write_quality_report(
            quality_report,
            _artifact(root, artifacts, "quality_report"),
            _artifact(root, artifacts, "quality_report_html"),
        )
        audit_log.append(
            {
                "stage": "quality",
                "status": quality_report.get("status"),
                "artifact": artifacts["quality_report"],
                "issue_count": quality_report.get("issue_count", 0),
            }
        )
        audit_log.extend(
            {
                "operation_id": item.get("operation_id"),
                "node_id": item.get("node_id"),
                "source_id": item.get("source_id"),
                "stage": "render",
                "status": item.get("status"),
                "error_code": item.get("error_code"),
                "duration_ms": item.get("duration_ms"),
            }
            for item in render_report.get("operations", [])
        )
        status = _final_status(render_report, quality_report, resolved)
        result = _run_result(
            root,
            artifacts,
            status,
            resolved,
            render_report,
            integrity,
            style_bindings,
            timings,
            bundle=bundle,
            capability_report=capability_report,
        )
        audit_log.append({"stage": "workflow", "status": status, "output": artifacts["styled_docx"]})
    except DocumentEngineError as exc:
        audit_log.append({"stage": "compile", "status": "blocked", **exc.to_dict()})
        result = _failure_result(root, artifacts, "blocked", exc, timings)
    except Exception as exc:
        error = DocumentEngineError("Unexpected compile failure.", code="RENDER_OPERATION_FAILED", category="engine", details={"error_type": type(exc).__name__, "message": str(exc)})
        audit_log.append({"stage": "compile", "status": "failed", **error.to_dict()})
        result = _failure_result(root, artifacts, "failed", error, timings)
    to_json_file({"schema_version": "audit-log-v3", "job_id": manifest.job_id, "document_id": manifest.document_id, "entries": audit_log}, _artifact(root, artifacts, "audit_log"))
    to_json_file(result, _artifact(root, artifacts, "run_result"))
    return result


def _load_template_snapshot(root: Path, manifest: JobManifest) -> TemplateBundle:
    snapshot_path = _safe_workspace_path(root, manifest.template_source)
    snapshot = from_json_file(snapshot_path)
    template_root = snapshot_path.parent
    profile = TemplateProfile.from_dict(from_json_file(_safe_workspace_path(template_root, snapshot["profile"])))
    template_docx = _safe_workspace_path(template_root, snapshot["template_docx"]) if snapshot.get("template_docx") else None
    anchor_mapping_path = _safe_workspace_path(template_root, snapshot["anchor_mapping"]) if snapshot.get("anchor_mapping") else None
    anchor_mapping = StyleAnchorMapping.load(anchor_mapping_path) if anchor_mapping_path else None
    return TemplateBundle(
        profile=profile,
        template_docx=template_docx,
        source_type=str(snapshot.get("source_type", "json-profile")),
        source_path=template_root,
        template_uid=snapshot.get("template_uid"),
        anchor_mapping=anchor_mapping,
        anchor_mapping_path=anchor_mapping_path,
    )


def _artifact(root: Path, artifacts: Dict[str, str], key: str) -> Path:
    return _safe_workspace_path(root, artifacts[key])


def _safe_workspace_path(root: Path, value: str | Path) -> Path:
    raw = Path(value)
    if raw.is_absolute():
        candidate = raw.resolve()
    else:
        candidate = (root / raw).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise DocumentEngineError("Artifact path escapes the job workspace.", code="WORKSPACE_INVALID", category="security") from exc
    return candidate


def _final_status(render_report: Dict[str, Any], quality_report: Dict[str, Any], resolved: Dict[str, Any]) -> str:
    if render_report.get("status") == "blocked" or quality_report.get("status") == "blocked":
        return "blocked"
    if render_report.get("status") == "review_required" or quality_report.get("status") == "review_required" or resolved.get("required_review_count", 0):
        return "review_required"
    return "passed"


def _run_result(
    root: Path,
    artifacts: Dict[str, str],
    status: str,
    resolved: Dict[str, Any],
    render_report: Dict[str, Any],
    integrity: Dict[str, Any],
    style_bindings: Dict[str, Any],
    timings: Dict[str, float],
    *,
    bundle: TemplateBundle,
    capability_report: Dict[str, Any],
) -> Dict[str, Any]:
    return {
        "schema_version": "run-result-v2",
        "status": status,
        "output_docx": str(_artifact(root, artifacts, "styled_docx")),
        "required_review_count": int(resolved.get("required_review_count", 0)),
        "failed_operation_count": int(render_report.get("failed_operations", 0)),
        "content_integrity": integrity.get("status", "failed"),
        "template_validation": style_bindings.get("status", "invalid"),
        "template_source": {
            "source_type": bundle.source_type,
            "uses_external_template_docx": bundle.template_docx is not None,
            "template_uid": bundle.template_uid,
        },
        "capability_report": capability_report,
        "recognition_summary": _role_summary(resolved),
        "render_summary": {
            "status": render_report.get("status"),
            "success_operations": render_report.get("success_operations", 0),
            "failed_operations": render_report.get("failed_operations", 0),
            "review_operations": render_report.get("review_operations", 0),
            "style_apply_operations": sum(
                1
                for item in render_report.get("operations", [])
                if item.get("operation") in {"apply_paragraph_style", "apply_table_style"}
            ),
            "required_style_role_count": int(style_bindings.get("required_role_count", 0)),
            "bound_style_role_count": int(style_bindings.get("bound_role_count", 0)),
            "style_imported_count": len(render_report.get("style_import", {}).get("imported_style_ids", [])),
            "style_replaced_count": len(render_report.get("style_import", {}).get("replaced_style_ids", [])),
            "style_reused_count": len(render_report.get("style_import", {}).get("reused_style_ids", [])),
        },
        "performance": timings,
        "artifacts": {key: str(root / value) for key, value in artifacts.items()},
    }


def _failure_result(root: Path, artifacts: Dict[str, str], status: str, error: DocumentEngineError, timings: Dict[str, float]) -> Dict[str, Any]:
    return {
        "schema_version": "run-result-v2",
        "status": status,
        "output_docx": str(_artifact(root, artifacts, "styled_docx")) if _artifact(root, artifacts, "styled_docx").exists() else None,
        "required_review_count": 0,
        "failed_operation_count": 0,
        "content_integrity": "not_completed",
        "template_validation": "not_completed",
        "recognition_summary": {},
        "render_summary": {},
        "performance": timings,
        "error": error.to_dict(),
        "artifacts": {key: str(root / value) for key, value in artifacts.items()},
    }


def _role_summary(resolved: Dict[str, Any]) -> Dict[str, int]:
    summary: Dict[str, int] = {}
    for decision in resolved.get("decisions", []):
        role = str(decision.get("role", "unknown"))
        summary[role] = summary.get(role, 0) + 1
    return summary


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 3)


def _existing_audit_entries(path: Path) -> list[Dict[str, Any]]:
    if not path.exists():
        return []
    try:
        payload = from_json_file(path)
        return [dict(item) for item in payload.get("entries", [])]
    except (OSError, ValueError, TypeError):
        return []
