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
from document_engine.template.loader import load_template_bundle
from document_engine.template.style_catalog import build_style_catalog
from document_engine.utils.errors import DocumentEngineError
from document_engine.utils.json_io import to_json_file


def prepare_document(
    input_path: str | Path,
    template: str | Path | None,
    workspace: str | Path,
    *,
    config: EngineConfig | None = None,
    template_type: str = "auto",
    template_repository: str | Path = "template_repository",
    require_empty_workspace: bool = True,
) -> Dict[str, Any]:
    """Extract source facts and create a replayable external decision package."""

    source = Path(input_path).resolve()
    if source.suffix.lower() != ".docx":
        raise DocumentEngineError("The first enterprise workflow accepts DOCX input only.", code="UNSUPPORTED_INPUT", category="input")
    root = Path(workspace).resolve()
    _initialize_workspace(root, require_empty_workspace)
    input_copy = root / "input.docx"
    shutil.copy2(source, input_copy)
    bundle = load_template_bundle(template, template_type=template_type, project_root=Path.cwd(), template_repository=template_repository)
    snapshot = _snapshot_template(bundle, root / "template")
    catalog_source = (root / "template" / snapshot["template_docx"]) if snapshot.get("template_docx") else input_copy
    catalog = build_style_catalog(catalog_source, template_uid=snapshot.get("template_uid"))

    timings: Dict[str, float] = {}
    started = time.perf_counter()
    raw_document = extract_raw_document(input_copy)
    timings["extract_ms"] = _elapsed_ms(started)
    started = time.perf_counter()
    feature_report = build_feature_report(raw_document)
    timings["feature_ms"] = _elapsed_ms(started)
    started = time.perf_counter()
    rule_evidence = generate_rule_evidence(feature_report)
    timings["rules_ms"] = _elapsed_ms(started)
    request = build_decision_request(raw_document, feature_report, rule_evidence)

    effective = config or EngineConfig()
    effective.template_uid = catalog.template_uid
    effective.template_hash = catalog.template_hash
    effective.schema_versions.update(
        {
            "raw_document": raw_document.version,
            "source_reference": "source-reference-v1",
            "decision_request": request.schema_version,
            "decision_response": "structure-decision-response-v1",
            "document_tree": "document-tree-v3",
            "render_tree": "render-tree-v3",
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
    to_json_file(raw_document.source_inventory, root / artifacts["source_inventory"])
    to_json_file(feature_report, root / artifacts["feature_report"])
    to_json_file(rule_evidence, root / artifacts["rule_evidence"])
    to_json_file(request.to_dict(), root / artifacts["decision_request"])
    to_json_file(catalog.to_dict(), root / artifacts["style_catalog"])
    to_json_file(manifest.to_dict(), root / "job_manifest.json")
    to_json_file(manifest.to_dict(), root / artifacts["run_manifest"])
    to_json_file({"schema_version": "performance-timings-v1", **timings}, root / "prepare_metrics.json")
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
        "raw_document": "raw_document.json",
        "feature_report": "feature_report.json",
        "rule_evidence": "rule_evidence.json",
        "decision_request": "decision_request.json",
        "decision_response": "decision_response.json",
        "resolved_decisions": "resolved_decisions.json",
        "tree": "tree.json",
        "tree_validation_report": "tree_validation_report.json",
        "style_catalog": "style_catalog.json",
        "style_bindings": "style_bindings.json",
        "style_import_report": "style_import_report.json",
        "render": "render.json",
        "render_report": "render_report.json",
        "content_integrity_report": "content_integrity_report.json",
        "quality_report": "quality_report.json",
        "quality_report_html": "quality_report.html",
        "audit_log": "audit_log.json",
        "styled_docx": "styled.docx",
        "run_result": "run_result.json",
    }


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 3)
