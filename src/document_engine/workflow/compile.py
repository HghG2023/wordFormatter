from __future__ import annotations

import time
import os
import platform
import shutil
import traceback
from pathlib import Path, PurePosixPath
from typing import Any, Dict

from document_engine.contracts.decision import StructureDecisionRequest, StructureDecisionResponse
from document_engine.contracts.job_manifest import JobManifest
from document_engine.quality.checker import QualityChecker
from document_engine.quality.report import write_quality_report
from document_engine.raw.serializer import load_raw_document
from document_engine.recognition.decision_resolver import resolve_decisions
from document_engine.recognition.heading_hierarchy import analyze_heading_hierarchy, annotate_unresolved_heading_issues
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
from document_engine.refinement.config import RefinementConfig
from document_engine.utils.hashing import canonical_hash
from document_engine.utils.redaction import redact_payload, redact_text
from document_engine.workflow.events import append_workflow_event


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
            failure_path = root / "failure_report.json"
            entries = _existing_audit_entries(audit_path)
            entries.append({"stage": "compile", "status": "blocked", **error.to_dict()})
            _write_compile_failure(root, error, exc)
            append_workflow_event(root, {
                "stage": "compile", "event": "compile_failed", "status": "blocked",
                "error_type": type(exc).__name__, "error_code": error.code,
            })
            result = {
                "schema_version": "run-result-v2",
                "status": "blocked",
                "output_docx": None,
                "error": redact_payload(error.to_dict()),
                "artifacts": {
                    "audit_log": str(audit_path),
                    "workflow_events": str(root / "workflow_events.jsonl"),
                    "failure_report": str(failure_path),
                    "run_result": str(root / "run_result.json"),
                },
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
    artifacts.setdefault("pre_finalize_integrity_report", "pre_finalize_integrity_report.json")
    artifacts.setdefault("post_finalize_integrity_report", "post_finalize_integrity_report.json")
    artifacts.setdefault("workflow_events", "workflow_events.jsonl")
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
        heading_report = analyze_heading_hierarchy(request, response)
        annotate_unresolved_heading_issues(response, heading_report)
        heading_report_path = _artifact(root, artifacts, "heading_hierarchy_report")
        if heading_report_path.exists():
            previous_heading_report = dict(from_json_file(heading_report_path))
            heading_report = {
                **previous_heading_report,
                "status": heading_report["status"],
                "heading_count": heading_report["heading_count"],
                "level_counts": heading_report["level_counts"],
                "issue_count": heading_report["issue_count"],
                "issue_source_ids": heading_report["issue_source_ids"],
                "outline": heading_report["outline"],
                "issues": heading_report["issues"],
                "final_validation": heading_report,
            }
        to_json_file(heading_report, heading_report_path)
        audit_log.append(
            {
                "stage": "heading_hierarchy",
                "status": heading_report["status"],
                "artifact": artifacts["heading_hierarchy_report"],
                "heading_count": heading_report["heading_count"],
                "issue_count": heading_report["issue_count"],
            }
        )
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
        append_workflow_event(root, {
            "stage": "tree", "event": "tree_compiled", "status": "passed",
            "duration_ms": timings["tree_ms"], "artifact_path": artifacts["tree"],
        })

        bundle = _load_template_snapshot(root, manifest)
        refinement_config = RefinementConfig.from_dict(manifest.config.refinement)
        from document_engine.refinement.contracts import NativeWordInventory, RefinementPlan

        inventory_payload = from_json_file(_artifact(root, artifacts, "native_word_inventory"))
        inventory = NativeWordInventory.from_dict(inventory_payload)
        tree_hash = canonical_hash(tree.to_dict())
        inventory.tree_hash = tree_hash
        inventory.template_hash = manifest.config.template_hash
        inventory.config_hash = canonical_hash(manifest.config.to_dict())
        inventory.template_version = bundle.profile.version
        to_json_file(inventory.to_dict(), _artifact(root, artifacts, "native_word_inventory"))
        object_registry = None
        registry_payload: Dict[str, Any] = {"schema_version": "object-registry-v1", "objects": {}, "by_node": {}, "by_source": {}}
        if refinement_config.enabled:
            from document_engine.refinement.object_identity import ObjectRegistry

            object_registry = ObjectRegistry.build(tree, inventory)
            registry_payload = object_registry.to_dict()
        registry_payload.update({
            "source_sha256": raw_document.source_sha256,
            "tree_hash": tree_hash,
            "template_hash": manifest.config.template_hash,
            "config_hash": inventory.config_hash,
        })
        to_json_file(registry_payload, _artifact(root, artifacts, "object_registry"))
        started = time.perf_counter()
        if refinement_config.enabled:
            from document_engine.refinement.context import RefinementContext
            from document_engine.refinement.orchestrator import RefinementOrchestrator

            rule_evidence = from_json_file(_artifact(root, artifacts, "rule_evidence"))
            refinement_context = RefinementContext(
                raw_document=raw_document,
                document_tree=tree,
                inventory=inventory,
                object_registry=object_registry,
                config=refinement_config,
                resolved_decisions=resolved,
                rule_evidence=rule_evidence,
                source_sha256=raw_document.source_sha256,
                tree_hash=tree_hash,
                template_hash=manifest.config.template_hash,
                config_hash=inventory.config_hash,
                template_version=bundle.profile.version,
                source_path=str(_safe_workspace_path(root, manifest.input_path)),
            )
            refinement_orchestrator = RefinementOrchestrator()
            refinement_plan = refinement_orchestrator.plan(refinement_context)
            if manifest.config.scope_policy == "strict-selected" and manifest.config.capability_config:
                from document_engine.application.capabilities import apply_object_overrides

                override_report = apply_object_overrides(refinement_plan, manifest.config.capability_config)
                if override_report:
                    audit_log.append({"stage": "capability_object_overrides", "status": "passed", "items": override_report})
            micro_plugin = refinement_orchestrator.plugins.get("micro_typography")
            if micro_plugin and getattr(micro_plugin, "last_analysis", None) is not None:
                _write_micro_typography_sidecars(root, artifacts, micro_plugin.last_analysis, micro_plugin.last_plan)
        else:
            refinement_plan = RefinementPlan(
                source_sha256=raw_document.source_sha256,
                tree_hash=tree_hash,
                template_hash=manifest.config.template_hash,
                config_hash=inventory.config_hash,
                tool_version=inventory.tool_version,
                template_version=bundle.profile.version,
                execution_environment={"platform": platform.system(), "python": platform.python_version()},
                status="disabled",
            )
        timings["refinement_plan_ms"] = _elapsed_ms(started)
        to_json_file(refinement_plan.to_dict(), _artifact(root, artifacts, "document_refinement_plan"))
        plan_issues = refinement_plan.validate()
        scope_issues: list[dict[str, Any]] = []
        if manifest.config.scope_policy == "strict-selected":
            from document_engine.application.capabilities import validate_refinement_scope

            scope_issues = validate_refinement_scope(refinement_plan, set(manifest.config.selected_capabilities))
            plan_issues.extend(scope_issues)
        refinement_validation = {
            "schema_version": "refinement-validation-report-v1",
            "source_sha256": refinement_plan.source_sha256,
            "tree_hash": refinement_plan.tree_hash,
            "template_hash": refinement_plan.template_hash,
            "config_hash": refinement_plan.config_hash,
            "status": "failed" if plan_issues or refinement_plan.status == "blocked" else ("review_required" if refinement_plan.review_items else "passed"),
            "intent_count": len(refinement_plan.intents),
            "review_count": len(refinement_plan.review_items),
            "issues": plan_issues,
        }
        _stamp_report(refinement_validation, refinement_plan)
        to_json_file(refinement_validation, _artifact(root, artifacts, "refinement_validation_report"))
        _write_review_artifacts(root, artifacts, refinement_plan)
        audit_log.append({
            "stage": "refinement_plan",
            "status": refinement_plan.status,
            "artifact": artifacts["document_refinement_plan"],
            "intent_count": len(refinement_plan.intents),
            "review_count": len(refinement_plan.review_items),
            "duration_ms": timings["refinement_plan_ms"],
        })
        append_workflow_event(root, {
            "stage": "refinement", "event": "refinement_plan_compiled",
            "status": refinement_plan.status, "duration_ms": timings["refinement_plan_ms"],
            "artifact_path": artifacts["document_refinement_plan"],
        })
        if scope_issues:
            raise DocumentEngineError(
                "A capability attempted to write outside the explicitly selected scope.",
                code="CAPABILITY_SCOPE_VIOLATION",
                category="refinement",
                details={"issues": scope_issues},
            )
        if refinement_plan.status == "blocked":
            raise DocumentEngineError(
                "Refinement planning was blocked by structural risk or contract validation.",
                code="REFINEMENT_PLAN_BLOCKED",
                category="refinement",
                details={"review_items": [item.to_dict() for item in refinement_plan.review_items]},
            )
        if refinement_config.enabled and refinement_config.mode in {"dry_run", "audit_only"}:
            result = _refinement_only_result(root, artifacts, refinement_plan, refinement_config, timings)
            audit_log.append({"stage": "workflow", "status": result["status"], "mode": refinement_config.mode})
            to_json_file({"schema_version": "audit-log-v3", "job_id": manifest.job_id, "document_id": manifest.document_id, "entries": audit_log}, _artifact(root, artifacts, "audit_log"))
            to_json_file(result, _artifact(root, artifacts, "run_result"))
            return result
        catalog = StyleCatalog.from_dict(from_json_file(_artifact(root, artifacts, "style_catalog")))
        style_bindings = StyleBindingResolver().resolve(
            tree,
            bundle.profile,
            catalog,
            anchor_mapping=bundle.anchor_mapping,
            strict=False,
            required_roles=refinement_plan.required_semantic_roles,
            fallback_styles=refinement_plan.fallback_styles,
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
            selected_capabilities=(
                manifest.config.selected_capabilities
                if manifest.config.scope_policy == "strict-selected"
                else None
            ),
        )
        if refinement_config.enabled:
            from document_engine.refinement.plan_compiler import RefinementPlanCompiler

            render_tree = RefinementPlanCompiler().compile(render_tree, refinement_plan)
        else:
            render_tree.refinement = {"schema_version": refinement_plan.schema_version, "status": "disabled", "intent_count": 0, "operation_count": 0}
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
        append_workflow_event(root, {
            "stage": "compile", "event": "render_plan_compiled", "status": "passed",
            "duration_ms": timings["render_tree_ms"], "artifact_path": artifacts["render"],
        })

        started = time.perf_counter()
        styled_target = _artifact(root, artifacts, "styled_docx")
        compilation_target = styled_target.with_name(f".{styled_target.name}.refinement.docx") if refinement_config.enabled else styled_target
        render_report = DocxInPlaceCompiler().compile(
            render_tree,
            raw_document,
            _safe_workspace_path(root, manifest.input_path),
            compilation_target,
            template_bundle=bundle,
            style_bindings=style_bindings,
            style_conflict_policy=manifest.config.style_conflict_policy,
            refinement_plan=refinement_plan if refinement_config.enabled else None,
            retain_failure_snapshot=bool(refinement_config.retain_failure_snapshot),
        )
        timings["docx_compile_ms"] = _elapsed_ms(started)
        _stamp_report(render_report, refinement_plan)
        to_json_file(render_report, _artifact(root, artifacts, "render_report"))
        to_json_file(render_report, _artifact(root, artifacts, "render_execution_report"))
        to_json_file(render_report.get("style_import", {}), _artifact(root, artifacts, "style_import_report"))
        integrity = render_report.get("content_integrity", {})
        audit_log.append(
            {
                "stage": "render",
                "status": render_report.get("status"),
                "artifact": str(compilation_target.name),
                "duration_ms": timings["docx_compile_ms"],
            }
        )
        append_workflow_event(root, {
            "stage": "compile", "event": "operations_completed",
            "status": render_report.get("status"), "duration_ms": timings["docx_compile_ms"],
        })
        for item in render_report.get("operations", []):
            append_workflow_event(root, {
                "stage": "operation", "event": "operation_completed", "status": item.get("status"),
                "duration_ms": item.get("duration_ms"), "operation_id": item.get("operation_id"),
                "intent_id": item.get("origin_intent_id"),
                "source_ids": [item.get("source_id")] if item.get("source_id") else [],
                "error_code": item.get("error_code"),
            })

        field_update_report = _skipped_field_report(refinement_plan)
        field_validation_report = _skipped_report("field-validation-report-v1")
        layout_validation_report = _skipped_report("layout-validation-report-v1")
        visual_regression_report = _skipped_report("visual-regression-report-v1")
        pre_finalize_integrity = dict(integrity or _skipped_report("pre-finalize-integrity-report-v1"))
        post_finalize_integrity = _skipped_report("post-finalize-integrity-report-v1")
        if refinement_config.enabled and render_report.get("status") != "blocked" and compilation_target.exists():
            from document_engine.quality.field_validation import validate_fields
            from document_engine.quality.layout_validation import validate_layout
            from document_engine.quality.refinement_integrity import (
                aggregate_integrity_reports,
                compare_post_finalize_integrity,
                compare_refinement_integrity,
            )
            from document_engine.quality.visual_regression import compare_pdf
            from document_engine.renderer.finalizers import finalize_fields

            pre_finalize_snapshot = root / ".styled.pre-finalize.docx"
            shutil.copy2(compilation_target, pre_finalize_snapshot)
            pre_finalize_integrity = compare_refinement_integrity(
                _safe_workspace_path(root, manifest.input_path), pre_finalize_snapshot, refinement_plan,
            )
            append_workflow_event(root, {
                "stage": "integrity", "event": "pre_finalize_integrity_completed",
                "status": pre_finalize_integrity.get("status"),
                "artifact_path": artifacts["pre_finalize_integrity_report"],
            })
            started = time.perf_counter()
            append_workflow_event(root, {
                "stage": "word_com", "event": "finalization_started", "status": "started",
                "artifact_path": str(compilation_target.name),
            })
            field_update_report = finalize_fields(compilation_target, refinement_config.field_update, refinement_plan)
            timings["field_finalize_ms"] = _elapsed_ms(started)
            for event in field_update_report.get("events", []):
                append_workflow_event(root, {"stage": "word_com", **dict(event)})
            append_workflow_event(root, {
                "stage": "word_com", "event": "finalization_completed",
                "status": field_update_report.get("status"), "duration_ms": timings["field_finalize_ms"],
                "error_code": (field_update_report.get("error") or {}).get("code"),
            })
            post_finalize_integrity = compare_post_finalize_integrity(
                pre_finalize_snapshot, compilation_target, refinement_plan,
            )
            integrity = aggregate_integrity_reports(pre_finalize_integrity, post_finalize_integrity)
            append_workflow_event(root, {
                "stage": "integrity", "event": "post_finalize_integrity_completed",
                "status": post_finalize_integrity.get("status"),
                "artifact_path": artifacts["post_finalize_integrity_report"],
            })
            field_validation_report = validate_fields(
                compilation_target,
                refinement_plan,
                field_update_report,
                baseline_docx=_safe_workspace_path(root, manifest.input_path),
            )
            layout_validation_report = validate_layout(compilation_target, min_effective_dpi=int(refinement_config.image.get("min_effective_dpi", 150)))
            pdf_path = field_update_report.get("pdf_path")
            if refinement_config.quality.get("visual_regression", False):
                if pdf_path and Path(str(pdf_path)).is_file():
                    visual_regression_report = compare_pdf(pdf_path)
                else:
                    visual_regression_report = {
                        "schema_version": "visual-regression-report-v1",
                        "status": "failed",
                        "reason": "Visual regression was requested but no PDF was produced.",
                        "issues": [{
                            "code": "visual_pdf_missing",
                            "severity": "error",
                            "blocking": True,
                        }],
                    }
            else:
                visual_regression_report = _skipped_report("visual-regression-report-v1", "Visual regression is disabled by configuration.")
        for report in (
            field_update_report, field_validation_report, layout_validation_report,
            visual_regression_report, pre_finalize_integrity, post_finalize_integrity, integrity,
        ):
            _stamp_report(report, refinement_plan)
        to_json_file(field_update_report, _artifact(root, artifacts, "field_update_report"))
        to_json_file(field_validation_report, _artifact(root, artifacts, "field_validation_report"))
        to_json_file(layout_validation_report, _artifact(root, artifacts, "layout_validation_report"))
        to_json_file(visual_regression_report, _artifact(root, artifacts, "visual_regression_report"))
        to_json_file(pre_finalize_integrity, _artifact(root, artifacts, "pre_finalize_integrity_report"))
        to_json_file(post_finalize_integrity, _artifact(root, artifacts, "post_finalize_integrity_report"))
        to_json_file(integrity, _artifact(root, artifacts, "structural_integrity_report"))
        to_json_file(integrity, _artifact(root, artifacts, "content_integrity_report"))
        if refinement_config.plugin_enabled("micro_typography"):
            _write_micro_typography_execution_sidecars(
                root, artifacts, refinement_plan, render_report, integrity,
                layout_validation_report, visual_regression_report, field_update_report,
            )

        quality_report = QualityChecker().check(tree, render_tree, bundle.profile, resolved, {**render_report, "content_integrity": integrity})
        _merge_refinement_quality(
            quality_report,
            refinement_plan,
            field_update_report,
            field_validation_report,
            layout_validation_report,
            visual_regression_report,
        )
        if resolved.get("required_review_count", 0):
            quality_report["status"] = "review_required" if quality_report["status"] == "passed" else quality_report["status"]
            quality_report["metrics"]["required_review_count"] = resolved["required_review_count"]
        write_quality_report(
            quality_report,
            _artifact(root, artifacts, "quality_report"),
            _artifact(root, artifacts, "quality_report_html"),
        )
        if refinement_config.enabled:
            if quality_report["status"] != "blocked" and render_report.get("status") != "blocked" and field_update_report.get("status") != "failed" and compilation_target.exists():
                os.replace(compilation_target, styled_target)
                render_report["output_docx"] = str(styled_target)
                to_json_file(render_report, _artifact(root, artifacts, "render_report"))
                to_json_file(render_report, _artifact(root, artifacts, "render_execution_report"))
            else:
                compilation_target.unlink(missing_ok=True)
        audit_log.append(
            {
                "stage": "quality",
                "status": quality_report.get("status"),
                "artifact": artifacts["quality_report"],
                "issue_count": quality_report.get("issue_count", 0),
            }
        )
        append_workflow_event(root, {
            "stage": "quality", "event": "quality_aggregation_completed",
            "status": quality_report.get("status"), "artifact_path": artifacts["quality_report"],
        })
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
        result["required_review_count"] = int(resolved.get("required_review_count", 0)) + len(refinement_plan.review_items)
        result["refinement"] = {
            "status": refinement_plan.status,
            "intent_count": len(refinement_plan.intents),
            "review_count": len(refinement_plan.review_items),
            "field_freshness": field_update_report.get("freshness", "skipped"),
        }
        audit_log.append({"stage": "workflow", "status": status, "output": artifacts["styled_docx"]})
    except DocumentEngineError as exc:
        audit_log.append({"stage": "compile", "status": "blocked", **exc.to_dict()})
        _write_compile_failure(root, exc, exc)
        append_workflow_event(root, {"stage": "compile", "event": "compile_failed", "status": "blocked", "error_type": type(exc).__name__, "error_code": exc.code})
        result = _failure_result(root, artifacts, "blocked", exc, timings)
    except Exception as exc:
        error = DocumentEngineError("Unexpected compile failure.", code="RENDER_OPERATION_FAILED", category="engine", details={"error_type": type(exc).__name__, "message": str(exc)})
        audit_log.append({"stage": "compile", "status": "failed", **error.to_dict()})
        _write_compile_failure(root, error, exc)
        append_workflow_event(root, {"stage": "compile", "event": "compile_failed", "status": "failed", "error_type": type(exc).__name__, "error_code": error.code})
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


def _write_micro_typography_sidecars(root: Path, artifacts: Dict[str, str], analysis: Any, plan: Any) -> None:
    to_json_file(analysis.to_dict(include_text=False), _artifact(root, artifacts, "micro_typography_inventory"))
    to_json_file({
        "schema_version": analysis.schema_version,
        "source_sha256": analysis.source_sha256,
        "config_hash": analysis.config_hash,
        "spans": [span.to_dict() for paragraph in analysis.paragraphs for span in paragraph.language_spans],
        "metrics": analysis.metrics,
    }, _artifact(root, artifacts, "language_span_report"))
    to_json_file({
        "schema_version": analysis.schema_version,
        "source_sha256": analysis.source_sha256,
        "config_hash": analysis.config_hash,
        "policies": [item.to_dict() for item in analysis.policies],
    }, _artifact(root, artifacts, "resolved_text_policies"))
    to_json_file({
        "schema_version": analysis.schema_version,
        "source_sha256": analysis.source_sha256,
        "config_hash": analysis.config_hash,
        "findings": [finding.to_dict() for paragraph in analysis.paragraphs for finding in paragraph.cleanup_findings],
    }, _artifact(root, artifacts, "cleanup_findings"))
    to_json_file(plan.to_dict(), _artifact(root, artifacts, "micro_typography_plan"))
    to_json_file({
        "schema_version": analysis.schema_version,
        "source_sha256": analysis.source_sha256,
        "items": plan.review_items,
    }, _artifact(root, artifacts, "micro_typography_review_items"))


def _write_micro_typography_execution_sidecars(
    root: Path,
    artifacts: Dict[str, str],
    plan: Any,
    render_report: Dict[str, Any],
    integrity: Dict[str, Any],
    layout_report: Dict[str, Any],
    visual_report: Dict[str, Any],
    field_report: Dict[str, Any],
) -> None:
    micro_ids = {intent.intent_id for intent in plan.intents if intent.plugin == "micro_typography"}
    results = [item for item in render_report.get("operations", []) if item.get("origin_intent_id") in micro_ids]
    execution_status = "blocked" if any(item.get("status") in {"failed", "blocked", "unsupported"} for item in results) else "passed"
    to_json_file({
        "schema_version": "micro-typography-execution-report-v2",
        "status": execution_status,
        "source_sha256": plan.source_sha256,
        "tree_hash": plan.tree_hash,
        "template_hash": plan.template_hash,
        "config_hash": plan.config_hash,
        "operation_count": len(results),
        "results": results,
    }, _artifact(root, artifacts, "micro_typography_execution_report"))
    semantic = dict(integrity.get("semantic_business_text_hash", {}))
    fidelity_passed = integrity.get("status") == "passed" and semantic.get("expected") == semantic.get("after")
    to_json_file({
        "schema_version": "text-fidelity-report-v2",
        "status": "passed" if fidelity_passed else "failed",
        "source_sha256": plan.source_sha256,
        "business_content_invariant": semantic.get("expected") == semantic.get("after"),
        "expected_business_content_hash": semantic.get("expected"),
        "actual_business_content_hash": semantic.get("after"),
        "structural_integrity_status": integrity.get("status"),
    }, _artifact(root, artifacts, "text_fidelity_report"))
    expected_delta = sum(intent.expected_effects.paragraph_delta for intent in plan.intents if intent.plugin == "micro_typography")
    actual_delta = sum(int((item.get("actual_effects") or {}).get("paragraph_delta", 0)) for item in results)
    to_json_file({
        "schema_version": "cleanup-integrity-report-v2",
        "status": "passed" if execution_status == "passed" and expected_delta == actual_delta else "failed",
        "expected_paragraph_delta": expected_delta,
        "actual_paragraph_delta": actual_delta,
        "operation_count": sum(1 for item in results if str(item.get("operation", "")).startswith("cleanup.")),
    }, _artifact(root, artifacts, "cleanup_integrity_report"))
    pdf_path = field_report.get("pdf_path")
    visual_available = bool(pdf_path)
    to_json_file({
        "schema_version": "layout-convergence-report-v2",
        "status": visual_report.get("status", "not_available") if visual_available else "not_available",
        "visual_validation": "available" if visual_available else "not_available",
        "backend": field_report.get("backend", "not_available"),
        "pdf_path": pdf_path,
        "layout_validation": layout_report,
        "visual_regression": visual_report,
    }, _artifact(root, artifacts, "layout_convergence_report"))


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
        "output_docx": str(_artifact(root, artifacts, "styled_docx")) if _artifact(root, artifacts, "styled_docx").exists() else None,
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
    result = {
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
        "error": redact_payload(error.to_dict()),
        "artifacts": {key: str(root / value) for key, value in artifacts.items()},
    }
    failure_path = root / "failure_report.json"
    if failure_path.exists():
        result["artifacts"]["failure_report"] = str(failure_path)
    return result


def _write_compile_failure(root: Path, error: DocumentEngineError, original: BaseException) -> None:
    lines = [redact_text(line).rstrip() for line in traceback.format_exception(type(original), original, original.__traceback__)]
    to_json_file({
        "schema_version": "failure-report-v1",
        "status": "blocked" if error.blocking else "failed",
        "error": redact_payload(error.to_dict()),
        "exception_chain": lines,
    }, root / "failure_report.json")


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


def _write_review_artifacts(root: Path, artifacts: Dict[str, str], plan) -> None:
    from document_engine.quality.review_report import write_review_report

    payload = {
        "schema_version": "review-items-v1",
        "source_sha256": plan.source_sha256,
        "tree_hash": plan.tree_hash,
        "template_hash": plan.template_hash,
        "config_hash": plan.config_hash,
        "tool_version": plan.tool_version,
        "rule_version": plan.rule_version,
        "template_version": plan.template_version,
        "execution_environment": plan.execution_environment,
        "items": [item.to_dict() for item in plan.review_items],
    }
    to_json_file(payload, _artifact(root, artifacts, "review_items"))
    write_review_report(payload["items"], _artifact(root, artifacts, "review_report_html"))


def _refinement_only_result(root: Path, artifacts: Dict[str, str], plan, config: RefinementConfig, timings: Dict[str, float]) -> Dict[str, Any]:
    field_report = _skipped_field_report(plan, f"Refinement mode is {config.mode}; no DOCX was modified.")
    structural = _skipped_report("structural-integrity-report-v1", f"Refinement mode is {config.mode}; apply-time comparison was not run.", plan)
    layout = _skipped_report("layout-validation-report-v1", f"Refinement mode is {config.mode}; apply-time layout checks were not run.", plan)
    if config.mode == "audit_only":
        from document_engine.quality.layout_validation import validate_layout

        from document_engine.quality.content_integrity import validate_docx_package

        source = root / "input.docx"
        package = validate_docx_package(source)
        structural = {
            **_skipped_report("structural-integrity-report-v1", "Audit-only package and relationship validation completed.", plan),
            "status": package["status"],
            "package_validation": package,
            "issues": package["issues"],
        }
        layout = validate_layout(source, min_effective_dpi=int(config.image.get("min_effective_dpi", 150)))
        _stamp_report(layout, plan)
    visual = _skipped_report("visual-regression-report-v1", f"Refinement mode is {config.mode}; no PDF was generated.", plan)
    for key, value in (
        ("field_update_report", field_report),
        ("field_validation_report", _skipped_report("field-validation-report-v1", "No fields were written.", plan)),
        ("pre_finalize_integrity_report", _skipped_report("pre-finalize-integrity-report-v1", f"Refinement mode is {config.mode}; apply-time comparison was not run.", plan)),
        ("post_finalize_integrity_report", _skipped_report("post-finalize-integrity-report-v1", f"Refinement mode is {config.mode}; Word finalization was not run.", plan)),
        ("structural_integrity_report", structural),
        ("content_integrity_report", structural),
        ("layout_validation_report", layout),
        ("visual_regression_report", visual),
        ("render_execution_report", _skipped_report("render-execution-report-v1", "No render operations were executed.", plan)),
        ("render_report", _skipped_report("render-execution-report-v1", "No render operations were executed.", plan)),
    ):
        to_json_file(value, _artifact(root, artifacts, key))
    status = "review_required" if plan.review_items else "passed"
    if structural.get("status") == "failed" or layout.get("status") == "failed":
        status = "blocked"
    quality = {
        "schema_version": "quality-report-v2",
        "status": status,
        "blocking_issue_count": int(status == "blocked"),
        "issue_count": len(plan.review_items) + len(structural.get("issues", [])) + len(layout.get("issues", [])),
        "issues": [
            {
                "issue_id": f"Q{index:04d}",
                "severity": item.severity,
                "node_id": None,
                "source_ref": item.source_ids[0] if item.source_ids else None,
                "message": item.message,
                "suggestion": "Review the refinement sidecar.",
                "blocking": item.blocking,
            }
            for index, item in enumerate(plan.review_items, start=1)
        ],
        "metrics": {"refinement_intents": len(plan.intents), "refinement_reviews": len(plan.review_items), "mode": config.mode},
    }
    _stamp_report(quality, plan)
    write_quality_report(quality, _artifact(root, artifacts, "quality_report"), _artifact(root, artifacts, "quality_report_html"))
    return {
        "schema_version": "run-result-v3",
        "status": status,
        "mode": config.mode,
        "output_docx": None,
        "required_review_count": len(plan.review_items),
        "failed_operation_count": 0,
        "content_integrity": "not_applicable",
        "template_validation": "not_run",
        "performance": timings,
        "artifacts": {key: str(root / value) for key, value in artifacts.items()},
    }


def _skipped_field_report(plan, reason: str = "Refinement is disabled.") -> Dict[str, Any]:
    payload = _skipped_report("field-update-report-v1", reason, plan)
    payload.update({
        "backend": "none",
        "selected_backend": "none",
        "freshness": "skipped",
        "available": True,
        "require_fresh_results": False,
    })
    return payload


def _skipped_report(schema_version: str, reason: str = "Not requested.", plan=None) -> Dict[str, Any]:
    payload = {"schema_version": schema_version, "status": "skipped", "reason": reason, "issues": []}
    if plan is not None:
        payload.update({
            "source_sha256": plan.source_sha256,
            "tree_hash": plan.tree_hash,
            "template_hash": plan.template_hash,
            "config_hash": plan.config_hash,
            "tool_version": plan.tool_version,
            "rule_version": plan.rule_version,
            "template_version": plan.template_version,
            "execution_environment": plan.execution_environment,
        })
    return payload


def _merge_refinement_quality(
    quality_report: Dict[str, Any],
    plan,
    field_update_report: Dict[str, Any],
    field_validation_report: Dict[str, Any],
    layout_validation_report: Dict[str, Any],
    visual_regression_report: Dict[str, Any],
) -> None:
    issues = quality_report.setdefault("issues", [])
    counter = len(issues) + 1

    def add(severity: str, code: str, message: str, *, blocking: bool, metadata: Dict[str, Any] | None = None) -> None:
        nonlocal counter
        issues.append({
            "issue_id": f"Q{counter:04d}",
            "severity": severity,
            "node_id": None,
            "source_ref": None,
            "message": message,
            "suggestion": "Inspect the refinement review and sidecar evidence.",
            "blocking": blocking,
            "metadata": {"code": code, **(metadata or {})},
        })
        counter += 1

    for item in plan.review_items:
        add(item.severity, item.code, item.message, blocking=item.blocking, metadata={"review_id": item.review_id, "plugin": item.plugin, "source_ids": item.source_ids})
    if field_update_report.get("status") == "failed":
        add("error", "field_update_failed", "The selected field finalizer did not satisfy the configured freshness policy.", blocking=True, metadata={"field_update": field_update_report.get("error")})
    for report_name, report in (
        ("field", field_validation_report),
        ("layout", layout_validation_report),
        ("visual", visual_regression_report),
    ):
        for item in report.get("issues", []):
            add(str(item.get("severity", "error" if item.get("blocking") else "warning")), str(item.get("code", f"{report_name}_validation_issue")), f"{report_name.title()} validation: {item.get('code', 'issue')}", blocking=bool(item.get("blocking", False)), metadata={"validation_issue": item})
    blocking_count = sum(1 for item in issues if item.get("blocking"))
    quality_report["blocking_issue_count"] = blocking_count
    quality_report["issue_count"] = len(issues)
    quality_report["status"] = "blocked" if blocking_count else ("review_required" if issues else "passed")
    quality_report["schema_version"] = "quality-report-v2"
    quality_report.update({
        "source_sha256": plan.source_sha256,
        "tree_hash": plan.tree_hash,
        "template_hash": plan.template_hash,
        "config_hash": plan.config_hash,
        "tool_version": plan.tool_version,
        "rule_version": plan.rule_version,
        "template_version": plan.template_version,
        "execution_environment": plan.execution_environment,
    })
    quality_report.setdefault("metrics", {}).update({
        "refinement_intents": len(plan.intents),
        "refinement_reviews": len(plan.review_items),
        "field_freshness": field_update_report.get("freshness", "skipped"),
    })


def _stamp_report(report: Dict[str, Any], plan) -> Dict[str, Any]:
    report.update({
        "source_sha256": plan.source_sha256,
        "tree_hash": plan.tree_hash,
        "template_hash": plan.template_hash,
        "config_hash": plan.config_hash,
        "tool_version": plan.tool_version,
        "rule_version": plan.rule_version,
        "template_version": plan.template_version,
        "execution_environment": plan.execution_environment,
    })
    return report
