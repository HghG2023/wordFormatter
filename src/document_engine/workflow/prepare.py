from __future__ import annotations

import shutil
import time
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from document_engine.contracts.job_manifest import EngineConfig, JobManifest
from document_engine.input.package_inventory import sha256_file
from document_engine.raw.extractor import extract_raw_document
from document_engine.raw.serializer import save_raw_document
from document_engine.recognition.decision_orchestrator import build_decision_request
from document_engine.recognition.feature_builder import build_feature_report
from document_engine.recognition.rule_evidence import generate_rule_evidence
from document_engine.recognition.providers.base import StructureDecisionProvider
from document_engine.template.loader import load_template_bundle
from document_engine.template.style_catalog import build_style_catalog
from document_engine.utils.errors import DocumentEngineError
from document_engine.utils.json_io import to_json_file
from document_engine.refinement.config import resolve_refinement_config
from document_engine.refinement.contracts import NativeWordInventory
from document_engine.refinement.native_inventory import build_native_word_inventory
from document_engine.utils.hashing import canonical_hash


def prepare_document(
    input_path: str | Path,
    template: str | Path | None,
    workspace: str | Path,
    *,
    config: EngineConfig | None = None,
    template_type: str = "auto",
    template_repository: str | Path = "template_repository",
    require_empty_workspace: bool = True,
    template_decision_provider: StructureDecisionProvider | None = None,
) -> Dict[str, Any]:
    """Extract source facts and create a replayable external decision package."""

    root = Path(workspace).resolve()
    try:
        return _prepare_document(
            input_path,
            template,
            root,
            config=config,
            template_type=template_type,
            template_repository=template_repository,
            require_empty_workspace=require_empty_workspace,
            template_decision_provider=template_decision_provider,
        )
    except Exception as exc:
        error = _as_engine_error(exc, "Prepare failed before a decision package could be completed.")
        if error.code != "OUTPUT_CONFLICT":
            try:
                root.mkdir(parents=True, exist_ok=True)
                entries = _existing_audit_entries(root / "audit_log.json")
                entries.append({"stage": "prepare", "status": "failed", **error.to_dict()})
                to_json_file({"schema_version": "audit-log-v3", "entries": entries}, root / "audit_log.json")
                to_json_file(
                    {
                        "schema_version": "run-result-v2",
                        "status": "blocked" if error.blocking else "failed",
                        "output_docx": None,
                        "error": error.to_dict(),
                        "artifacts": {"audit_log": str(root / "audit_log.json"), "run_result": str(root / "run_result.json")},
                    },
                    root / "run_result.json",
                )
            except OSError:
                pass
        raise


def _prepare_document(
    input_path: str | Path,
    template: str | Path | None,
    workspace: str | Path,
    *,
    config: EngineConfig | None = None,
    template_type: str = "auto",
    template_repository: str | Path = "template_repository",
    require_empty_workspace: bool = True,
    template_decision_provider: StructureDecisionProvider | None = None,
) -> Dict[str, Any]:
    overall_started = time.perf_counter()

    source = Path(input_path).resolve()
    if source.suffix.lower() != ".docx":
        raise DocumentEngineError("The first enterprise workflow accepts DOCX input only.", code="UNSUPPORTED_INPUT", category="input")
    if not source.exists() or not source.is_file():
        raise DocumentEngineError(
            "Input DOCX does not exist or is not a file.",
            code="INPUT_DOCX_INVALID",
            category="input",
            details={"input_path": str(source)},
        )
    root = Path(workspace).resolve()
    _initialize_workspace(root, require_empty_workspace)
    input_copy = root / "input.docx"
    shutil.copy2(source, input_copy)
    bundle = load_template_bundle(
        template,
        template_type=template_type,
        project_root=Path.cwd(),
        template_repository=template_repository,
        decision_provider=template_decision_provider,
    )
    snapshot = _snapshot_template(bundle, root / "template")
    catalog_source = (root / "template" / snapshot["template_docx"]) if snapshot.get("template_docx") else input_copy
    catalog = build_style_catalog(catalog_source, template_uid=snapshot.get("template_uid"))

    effective = config or EngineConfig()
    effective.refinement = resolve_refinement_config(
        explicit=effective.refinement or None,
        template=bundle.profile.refinement or None,
    ).to_dict()
    effective.template_uid = catalog.template_uid
    effective.template_hash = catalog.template_hash
    effective.validate()
    config_hash = canonical_hash(effective.to_dict())

    timings: Dict[str, float] = {}
    started = time.perf_counter()
    raw_document = extract_raw_document(input_copy)
    timings["extract_ms"] = _elapsed_ms(started)
    started = time.perf_counter()
    refinement_config = effective.refinement
    if refinement_config.get("enabled", False):
        native_inventory = build_native_word_inventory(
            input_copy,
            source_sha256=raw_document.source_sha256,
            template_hash=catalog.template_hash,
            config_hash=config_hash,
            template_version=bundle.profile.version,
            scan_headers_footers=bool(refinement_config["native_inventory"].get("scan_headers_footers", True)),
            scan_footnotes_endnotes=bool(refinement_config["native_inventory"].get("scan_footnotes_endnotes", True)),
        )
    else:
        native_inventory = NativeWordInventory(
            source_sha256=raw_document.source_sha256,
            template_hash=catalog.template_hash,
            config_hash=config_hash,
            tool_version=effective.engine_version,
            template_version=bundle.profile.version,
            counts={"scan_skipped": 1},
            execution_environment={"status": "disabled"},
        )
    timings["native_inventory_ms"] = _elapsed_ms(started)
    started = time.perf_counter()
    feature_report = build_feature_report(raw_document)
    timings["feature_ms"] = _elapsed_ms(started)
    started = time.perf_counter()
    rule_evidence = generate_rule_evidence(feature_report)
    timings["rules_ms"] = _elapsed_ms(started)
    request = build_decision_request(raw_document, feature_report, rule_evidence)

    effective.schema_versions.update(
        {
            "raw_document": raw_document.version,
            "source_reference": "source-reference-v1",
            "decision_request": request.schema_version,
            "decision_response": "structure-decision-response-v1",
            "document_tree": "document-tree-v3",
            "render_tree": "render-tree-v4",
            "native_word_inventory": native_inventory.schema_version,
            "document_refinement_plan": "document-refinement-plan-v1",
            "micro_typography": "micro-typography-v2",
        }
    )
    effective.validate()
    artifacts = _artifact_map()
    manifest = JobManifest(
        job_id=f"job_{uuid.uuid4().hex}",
        document_id=raw_document.document_id,
        input_path="input.docx",
        source_sha256=raw_document.source_sha256,
        workspace=".",
        template_source="template/template_snapshot.json",
        config=effective,
        artifacts=artifacts,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    save_raw_document(raw_document, root / artifacts["raw_document"])
    to_json_file(native_inventory.to_dict(), root / artifacts["native_word_inventory"])
    to_json_file(raw_document.source_inventory, root / artifacts["source_inventory"])
    to_json_file(feature_report, root / artifacts["feature_report"])
    to_json_file(rule_evidence, root / artifacts["rule_evidence"])
    to_json_file(request.to_dict(), root / artifacts["decision_request"])
    to_json_file(catalog.to_dict(), root / artifacts["style_catalog"])
    to_json_file(manifest.to_dict(), root / "job_manifest.json")
    to_json_file(manifest.to_dict(), root / artifacts["run_manifest"])
    micro_enabled = bool(refinement_config.get("micro_typography", {}).get("enabled", False))
    for key in (
        "micro_typography_inventory", "language_span_report", "resolved_text_policies", "cleanup_findings",
        "micro_typography_plan", "micro_typography_execution_report", "text_fidelity_report",
        "cleanup_integrity_report", "layout_convergence_report", "micro_typography_review_items",
    ):
        to_json_file({
            "schema_version": "micro-typography-v2",
            "status": "pending" if micro_enabled else "disabled",
            "source_sha256": raw_document.source_sha256,
            "config_hash": config_hash,
        }, root / artifacts[key])
    to_json_file({"schema_version": "performance-timings-v1", **timings}, root / "prepare_metrics.json")
    audit_entries = [
        {"stage": "workflow", "status": "started", "job_id": manifest.job_id, "document_id": manifest.document_id},
        {"stage": "input", "status": "success", "artifact": artifacts["source_inventory"], "source_sha256": raw_document.source_sha256},
        {"stage": "template", "status": "success", "source_type": snapshot["source_type"], "template_uid": snapshot.get("template_uid")},
        {"stage": "extract", "status": "success", "artifact": artifacts["raw_document"], "duration_ms": timings["extract_ms"]},
        {"stage": "native_inventory", "status": "success" if refinement_config.get("enabled", False) else "skipped", "artifact": artifacts["native_word_inventory"], "logical_field_count": len(native_inventory.fields), "risk_count": len(native_inventory.high_risk_structures), "duration_ms": timings["native_inventory_ms"]},
        {"stage": "features", "status": "success", "artifact": artifacts["feature_report"], "duration_ms": timings["feature_ms"]},
        {"stage": "rules", "status": "success", "artifact": artifacts["rule_evidence"], "duration_ms": timings["rules_ms"]},
        {"stage": "decision_request", "status": "success", "artifact": artifacts["decision_request"], "request_hash": request.request_hash},
        {"stage": "prepare", "status": "success", "duration_ms": _elapsed_ms(overall_started)},
    ]
    to_json_file(
        {"schema_version": "audit-log-v3", "job_id": manifest.job_id, "document_id": manifest.document_id, "entries": audit_entries},
        root / artifacts["audit_log"],
    )
    return {
        "status": "prepared",
        "workspace": str(root),
        "job_manifest": str(root / "job_manifest.json"),
        "decision_request": str(root / artifacts["decision_request"]),
        "request_hash": request.request_hash,
        "artifacts": {key: str(root / value) for key, value in artifacts.items()},
        "metrics": timings,
    }


def _initialize_workspace(root: Path, require_empty: bool) -> None:
    if root.exists() and require_empty and any(root.iterdir()):
        raise DocumentEngineError(
            "Workspace already exists and is not empty.",
            code="OUTPUT_CONFLICT",
            category="output",
            details={"workspace": str(root)},
        )
    root.mkdir(parents=True, exist_ok=True)


def _snapshot_template(bundle: Any, target: Path) -> Dict[str, Any]:
    target.mkdir(parents=True, exist_ok=True)
    profile_path = target / "template_profile.json"
    to_json_file(bundle.profile.to_dict(), profile_path)
    template_docx = None
    if bundle.template_docx:
        template_docx = target / "template.docx"
        shutil.copy2(bundle.template_docx, template_docx)
    anchor_mapping = None
    if bundle.anchor_mapping:
        anchor_mapping = target / "style_anchor_mapping.json"
        to_json_file(bundle.anchor_mapping.to_dict(), anchor_mapping)
    snapshot = {
        "schema_version": "template-snapshot-v2",
        "source_type": bundle.source_type,
        "template_uid": bundle.template_uid,
        "profile": str(profile_path.name),
        "template_docx": template_docx.name if template_docx else None,
        "anchor_mapping": anchor_mapping.name if anchor_mapping else None,
    }
    to_json_file(snapshot, target / "template_snapshot.json")
    return snapshot


def _artifact_map() -> Dict[str, str]:
    return {
        "run_manifest": "run_manifest.json",
        "source_inventory": "source_inventory.json",
        "native_word_inventory": "native_word_inventory.json",
        "raw_document": "raw_document.json",
        "feature_report": "feature_report.json",
        "rule_evidence": "rule_evidence.json",
        "decision_request": "decision_request.json",
        "decision_response": "decision_response.json",
        "heading_hierarchy_report": "heading_hierarchy_report.json",
        "resolved_decisions": "resolved_decisions.json",
        "tree": "tree.json",
        "tree_validation_report": "tree_validation_report.json",
        "style_catalog": "style_catalog.json",
        "style_bindings": "style_bindings.json",
        "style_import_report": "style_import_report.json",
        "render": "render.json",
        "render_report": "render_report.json",
        "render_execution_report": "render_execution_report.json",
        "document_refinement_plan": "document_refinement_plan.json",
        "micro_typography_inventory": "micro_typography_inventory.json",
        "language_span_report": "language_span_report.json",
        "resolved_text_policies": "resolved_text_policies.json",
        "cleanup_findings": "cleanup_findings.json",
        "micro_typography_plan": "micro_typography_plan.json",
        "micro_typography_execution_report": "micro_typography_execution_report.json",
        "text_fidelity_report": "text_fidelity_report.json",
        "cleanup_integrity_report": "cleanup_integrity_report.json",
        "layout_convergence_report": "layout_convergence_report.json",
        "micro_typography_review_items": "micro_typography_review_items.json",
        "refinement_validation_report": "refinement_validation_report.json",
        "object_registry": "object_registry.json",
        "field_update_report": "field_update_report.json",
        "field_validation_report": "field_validation_report.json",
        "pre_finalize_integrity_report": "pre_finalize_integrity_report.json",
        "post_finalize_integrity_report": "post_finalize_integrity_report.json",
        "structural_integrity_report": "structural_integrity_report.json",
        "layout_validation_report": "layout_validation_report.json",
        "visual_regression_report": "visual_regression_report.json",
        "review_items": "review_items.json",
        "review_report_html": "review_report.html",
        "content_integrity_report": "content_integrity_report.json",
        "quality_report": "quality_report.json",
        "quality_report_html": "quality_report.html",
        "audit_log": "audit_log.json",
        "workflow_events": "workflow_events.jsonl",
        "styled_docx": "styled.docx",
        "run_result": "run_result.json",
    }


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 3)


def _existing_audit_entries(path: Path) -> list[Dict[str, Any]]:
    if not path.exists():
        return []
    try:
        import json

        payload = json.loads(path.read_text(encoding="utf-8"))
        return [dict(item) for item in payload.get("entries", [])]
    except (OSError, ValueError, TypeError):
        return []


def _as_engine_error(exc: Exception, message: str) -> DocumentEngineError:
    if isinstance(exc, DocumentEngineError):
        return exc
    return DocumentEngineError(
        message,
        code="VALIDATION_ERROR",
        category="engine",
        details={"error_type": type(exc).__name__, "message": str(exc)},
    )
