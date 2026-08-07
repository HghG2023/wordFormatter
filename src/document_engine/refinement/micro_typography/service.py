from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Any, Mapping
from zipfile import ZipFile

from docx import Document

from document_engine.refinement.micro_typography.configuration import resolve_micro_typography_config
from document_engine.refinement.native_inventory import build_native_word_inventory
from document_engine.renderer.operation_executor import execute_operation
from document_engine.renderer.source_locator import SourceLocator
from document_engine.utils.hashing import canonical_hash
from document_engine.utils.json_io import to_json_file
from document_engine.quality.cleanup_integrity import validate_cleanup_integrity
from document_engine.quality.layout_convergence import layout_convergence_report
from document_engine.quality.micro_typography_validation import validate_micro_typography_plan
from document_engine.quality.text_fidelity import validate_text_fidelity

from .analyzer import MicroTypographyAnalyzer
from .planner import MicroTypographyPlanner


class MicroTypographyService:
    """Analyze, plan, transact, verify, and publish phase-2-only changes."""

    def __init__(self, config: Mapping[str, Any] | None = None) -> None:
        self.config = resolve_micro_typography_config(config)

    def apply(
        self,
        input_docx: str | Path,
        output_docx: str | Path | None,
        *,
        report_dir: str | Path,
        semantic_roles: Mapping[str, str] | None = None,
        object_ids: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        source = Path(input_docx).resolve()
        target = Path(output_docx).resolve() if output_docx else None
        reports = Path(report_dir).resolve()
        reports.mkdir(parents=True, exist_ok=True)
        analysis = MicroTypographyAnalyzer(self.config).analyze(source, semantic_roles=semantic_roles, object_ids=object_ids)
        plan = MicroTypographyPlanner(self.config).plan(analysis)
        plan_validation = validate_micro_typography_plan(plan)
        if plan_validation["status"] != "passed":
            plan.status = "blocked"
        _write_analysis_reports(reports, analysis, plan)
        mode = str(self.config.get("mode", "apply"))
        if mode in {"dry_run", "audit_only"} or plan.status == "blocked":
            execution = {
                "schema_version": "micro-typography-execution-report-v2",
                "status": "not_run" if plan.status != "blocked" else "blocked",
                "mode": mode,
                "results": [],
                "plan_validation": plan_validation,
            }
            to_json_file(execution, reports / "micro_typography_execution_report.json")
            _write_not_run_quality(reports, analysis, plan)
            return {
                "status": "audit_only" if mode == "audit_only" else "planned" if mode == "dry_run" else "blocked",
                "output_docx": None,
                "report_dir": str(reports),
                "intent_count": len(plan.intents),
                "review_count": len(plan.review_items),
            }
        if target is None:
            raise ValueError("output_docx is required in apply mode")
        if source == target:
            raise ValueError("MicroTypographyService never overwrites the input DOCX")
        target.parent.mkdir(parents=True, exist_ok=True)
        transaction = target.with_name(f".{target.name}.micro-typography.transaction.docx")
        writing = target.with_name(f".{target.name}.micro-typography.writing.docx")
        transaction.unlink(missing_ok=True)
        writing.unlink(missing_ok=True)
        results: list[dict[str, Any]] = []
        before_inventory = build_native_word_inventory(source)
        try:
            shutil.copy2(source, transaction)
            document = Document(str(transaction))
            locator = SourceLocator(document)
            source_refs = {source_id: block.source_ref.to_dict() for source_id, block in locator.blocks.items()}
            failed = ""
            for intent in plan.intents:
                operation = _operation(intent, source_refs)
                if failed:
                    results.append({
                        "operation_id": operation["operation_id"], "operation": operation["operation"],
                        "status": "blocked", "message": f"Dependency transaction stopped after {failed}",
                        "actual_effects": {}, "expected_effects": operation["expected_effects"],
                    })
                    continue
                result = execute_operation(operation, locator).to_dict()
                results.append(result)
                if result["status"] in {"failed", "blocked", "unsupported"}:
                    failed = str(result["operation_id"])
            if failed:
                status = "blocked"
                fidelity = _blocked_fidelity(analysis, plan, failed)
                cleanup = {"schema_version": "cleanup-integrity-report-v2", "status": "not_run", "reason": f"operation_failed:{failed}"}
                structural = {"schema_version": "micro-typography-structural-integrity-v2", "status": "not_run"}
            else:
                document.save(str(writing))
                os.replace(writing, transaction)
                fidelity, after_analysis = validate_text_fidelity(analysis, transaction, plan, self.config)
                after_inventory = build_native_word_inventory(transaction)
                structural = _structural_integrity(source, transaction, before_inventory, after_inventory, plan.expected_paragraph_delta)
                cleanup = validate_cleanup_integrity(analysis, after_analysis, plan, results)
                status = "passed" if all(item["status"] == "passed" for item in (fidelity, structural, cleanup)) else "blocked"
                if status == "passed":
                    os.replace(transaction, target)
            execution = {
                "schema_version": "micro-typography-execution-report-v2",
                "status": status,
                "mode": mode,
                "source_sha256": analysis.source_sha256,
                "config_hash": analysis.config_hash,
                "plan_hash": canonical_hash(plan.to_dict()),
                "operation_count": len(results),
                "changed_operation_count": sum(1 for item in results if dict(item.get("actual_value") or {}).get("status") == "written"),
                "results": results,
                "plan_validation": plan_validation,
                "duration_ms": round((time.perf_counter() - started) * 1000, 3),
            }
            to_json_file(execution, reports / "micro_typography_execution_report.json")
            to_json_file(fidelity, reports / "text_fidelity_report.json")
            to_json_file(cleanup, reports / "cleanup_integrity_report.json")
            to_json_file(structural, reports / "micro_typography_structural_integrity_report.json")
            to_json_file(layout_convergence_report(backend="not_available"), reports / "layout_convergence_report.json")
            return {
                "status": status,
                "output_docx": str(target) if status == "passed" else None,
                "report_dir": str(reports),
                "intent_count": len(plan.intents),
                "changed_operation_count": execution["changed_operation_count"],
                "review_count": len(plan.review_items),
                "fidelity": fidelity,
                "cleanup_integrity": cleanup,
                "structural_integrity": structural,
                "duration_ms": execution["duration_ms"],
            }
        finally:
            transaction.unlink(missing_ok=True)
            writing.unlink(missing_ok=True)


def _operation(intent: dict[str, Any], source_refs: dict[str, Any]) -> dict[str, Any]:
    source_ids = list(intent.get("source_ids", []))
    try:
        refs = [source_refs[value] for value in source_ids]
    except KeyError as exc:
        raise ValueError(f"Plan source id no longer exists: {exc.args[0]}") from exc
    return {
        "operation_id": f"rop_{str(intent['intent_id']).removeprefix('micro_')}",
        "operation": intent["action"],
        "handler": intent.get("handler") or intent["action"],
        "node_id": intent.get("target_node_id"),
        "source_id": source_ids[0] if source_ids else "",
        "source_refs": refs,
        "value": intent.get("value"),
        "critical": True,
        "preconditions": intent.get("preconditions", {}),
        "metadata": {"plugin": "micro_typography", "rule_id": intent.get("rule_id"), "reason": intent.get("reason")},
        "domain": intent.get("domain"),
        "anchor": intent.get("anchor"),
        "text_span": intent.get("text_span"),
        "depends_on": [f"rop_{str(value).removeprefix('micro_')}" for value in intent.get("depends_on", [])],
        "expected_effects": intent.get("expected_effects", {}),
        "idempotency_key": intent.get("idempotency_key"),
        "rollback_group": intent.get("rollback_group"),
        "origin_intent_id": intent.get("intent_id"),
    }


def _write_analysis_reports(root: Path, analysis: Any, plan: Any) -> None:
    payload = analysis.to_dict(include_text=False)
    to_json_file(payload, root / "micro_typography_inventory.json")
    to_json_file({
        "schema_version": analysis.schema_version,
        "source_sha256": analysis.source_sha256,
        "config_hash": analysis.config_hash,
        "spans": [span.to_dict() for paragraph in analysis.paragraphs for span in paragraph.language_spans],
        "metrics": analysis.metrics,
    }, root / "language_span_report.json")
    to_json_file({
        "schema_version": analysis.schema_version,
        "source_sha256": analysis.source_sha256,
        "config_hash": analysis.config_hash,
        "policies": [item.to_dict() for item in analysis.policies],
    }, root / "resolved_text_policies.json")
    to_json_file({
        "schema_version": analysis.schema_version,
        "source_sha256": analysis.source_sha256,
        "config_hash": analysis.config_hash,
        "findings": [finding.to_dict() for paragraph in analysis.paragraphs for finding in paragraph.cleanup_findings],
    }, root / "cleanup_findings.json")
    to_json_file(plan.to_dict(), root / "micro_typography_plan.json")
    to_json_file({
        "schema_version": analysis.schema_version,
        "source_sha256": analysis.source_sha256,
        "items": plan.review_items,
    }, root / "micro_typography_review_items.json")


def _write_not_run_quality(root: Path, analysis: Any, plan: Any) -> None:
    to_json_file({"schema_version": "text-fidelity-report-v2", "status": "not_run", "business_content_hash": analysis.business_content_hash}, root / "text_fidelity_report.json")
    to_json_file({"schema_version": "cleanup-integrity-report-v2", "status": "not_run", "expected_paragraph_delta": plan.expected_paragraph_delta}, root / "cleanup_integrity_report.json")
    to_json_file(layout_convergence_report(backend="not_available"), root / "layout_convergence_report.json")


def _blocked_fidelity(analysis: Any, plan: Any, failed: str) -> dict[str, Any]:
    return {
        "schema_version": "text-fidelity-report-v2", "status": "not_run",
        "source_sha256": analysis.source_sha256, "authorized_change_count": len(plan.exact_change_manifest),
        "reason": f"operation_failed:{failed}",
    }


def _structural_integrity(source: Path, target: Path, before: Any, after: Any, paragraph_delta: int) -> dict[str, Any]:
    invariant_keys = {
        "tables", "sections", "drawings", "images", "omml", "content_controls", "hyperlinks",
        "revisions", "fields", "bookmarks", "comments", "footnotes", "endnotes", "page_numbering",
    }
    count_deltas = {key: int(after.counts.get(key, 0)) - int(before.counts.get(key, 0)) for key in sorted(invariant_keys)}
    media_before = _package_hashes(source, prefix="word/media/")
    media_after = _package_hashes(target, prefix="word/media/")
    rels_before = _relationship_targets(source)
    rels_after = _relationship_targets(target)
    passed = not any(count_deltas.values()) and media_before == media_after and rels_before == rels_after
    return {
        "schema_version": "micro-typography-structural-integrity-v2",
        "status": "passed" if passed else "failed",
        "invariant_count_deltas": count_deltas,
        "expected_paragraph_delta": paragraph_delta,
        "media_hashes_invariant": media_before == media_after,
        "relationship_targets_invariant": rels_before == rels_after,
        "package_part_count_before": len(before.parts),
        "package_part_count_after": len(after.parts),
    }


def _package_hashes(path: Path, *, prefix: str) -> dict[str, str]:
    import hashlib

    with ZipFile(path) as package:
        return {
            name: hashlib.sha256(package.read(name)).hexdigest()
            for name in sorted(package.namelist())
            if name.startswith(prefix) and not name.endswith("/")
        }


def _relationship_targets(path: Path) -> dict[str, str]:
    from lxml import etree
    with ZipFile(path) as package:
        result: dict[str, str] = {}
        for name in sorted(item for item in package.namelist() if item.endswith(".rels")):
            root = etree.fromstring(package.read(name))
            values = sorted(
                (
                    str(node.get("Id", "")), str(node.get("Type", "")),
                    str(node.get("Target", "")), str(node.get("TargetMode", "")),
                )
                for node in root
            )
            result[name] = canonical_hash(values)
        return result
