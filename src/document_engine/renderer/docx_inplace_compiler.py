from __future__ import annotations

import os
import shutil
import time
import heapq
from pathlib import Path
from typing import Any, Dict

from docx import Document

from document_engine.input.package_inventory import sha256_file
from document_engine.raw.schema import RawDocument
from document_engine.render_tree.schema import RenderTree
from document_engine.render_tree.validator import validate_render_tree
from document_engine.refinement.contracts import RefinementPlan
from document_engine.template.profile import TemplateBundle
from document_engine.utils.errors import DocumentEngineError

from .operation_executor import execute_operation
from .post_render_validator import validate_post_render
from .source_locator import SourceLocator
from .fallback_styles import ensure_configured_fallback_styles
from .style_importer import import_template_style_dependencies
from .template_package_importer import import_template_package_authority


class DocxInPlaceCompiler:
    """Formal first-delivery renderer: copy, bind, mutate in place, and verify."""

    def compile(
        self,
        render_tree: RenderTree,
        raw_document: RawDocument,
        input_docx: str | Path,
        output_docx: str | Path,
        *,
        template_bundle: TemplateBundle,
        style_bindings: Dict[str, Any],
        style_conflict_policy: str = "replace-template-owned",
        refinement_plan: RefinementPlan | None = None,
        retain_failure_snapshot: bool = False,
    ) -> Dict[str, Any]:
        started = time.perf_counter()
        source = Path(input_docx).resolve()
        target = Path(output_docx).resolve()
        if sha256_file(source) != raw_document.source_sha256:
            raise DocumentEngineError(
                "Input DOCX hash no longer matches the prepared RawDocument.",
                code="INPUT_DOCX_INVALID",
                category="input",
            )
        render_issues = validate_render_tree(render_tree)
        if render_issues:
            raise DocumentEngineError(
                "RenderTree failed validation before compilation.",
                code="RENDER_OPERATION_FAILED",
                category="render",
                details={"issues": render_issues},
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        if refinement_plan is None:
            return _compile_legacy_compatible(
                render_tree,
                source,
                target,
                template_bundle=template_bundle,
                style_bindings=style_bindings,
                style_conflict_policy=style_conflict_policy,
                started=started,
            )
        transaction = target.with_name(f".{target.name}.transaction.docx")
        writing = target.with_name(f".{target.name}.writing.docx")
        failure_snapshot = target.with_name(f".{target.stem}.failure-snapshot.docx")
        for stale in (transaction, writing, failure_snapshot):
            if stale.exists():
                stale.unlink()
        shutil.copy2(source, transaction)
        style_import = import_template_style_dependencies(
            transaction,
            template_bundle.template_docx,
            style_bindings,
            conflict_policy=style_conflict_policy,
        )
        if style_import["status"] == "blocked":
            transaction.unlink(missing_ok=True)
            return _report("blocked", target, [], style_import, {}, started)
        # Establish template package authority before refinement operations so
        # explicit section/header/footer micro policies are the final writer.
        template_package = import_template_package_authority(
            transaction,
            template_bundle.template_docx,
            include_header_footer=any(
                intent.plugin == "header_footer" or intent.domain == "header_footer"
                for intent in refinement_plan.intents
            ) or "header_footer" in refinement_plan.enabled_plugins,
        )
        if template_package["status"] == "blocked":
            transaction.unlink(missing_ok=True)
            return _report("blocked", target, [], style_import, {}, started, template_package)
        document = Document(str(transaction))
        style_import["fallback_styles"] = ensure_configured_fallback_styles(document, style_bindings)
        locator = SourceLocator(document)
        results = []
        failed_operation_id = ""
        for operation in _ordered_operations(render_tree):
            if failed_operation_id:
                results.append(_dependency_blocked_result(operation, failed_operation_id))
                continue
            result = execute_operation(operation.to_dict(), locator).to_dict()
            result["effect_validation"] = _validate_effect_budget(result)
            results.append(result)
            if result["status"] in {"failed", "blocked"} or result["effect_validation"]["status"] == "failed":
                failed_operation_id = operation.operation_id
        try:
            if failed_operation_id:
                snapshot = _retain_snapshot(document, failure_snapshot) if retain_failure_snapshot else None
                return _report("blocked", target, results, style_import, {}, started, template_package, failure_snapshot=snapshot)
            document.save(str(writing))
            os.replace(writing, transaction)
            integrity = validate_post_render(source, transaction, refinement_plan=refinement_plan)
            critical_failures = [item for item in results if item["status"] in {"failed", "blocked"} or item.get("effect_validation", {}).get("status") == "failed"]
            review_items = [item for item in results if item["status"] in {"review_required", "unsupported"}]
            integrity_blocked = integrity.get("status") in {"failed", "blocked"}
            integrity_review = integrity.get("status") == "review_required"
            status = "blocked" if critical_failures or integrity_blocked else ("review_required" if review_items or integrity_review else "passed")
            if status != "blocked":
                os.replace(transaction, target)
            snapshot = _copy_failure_snapshot(transaction, failure_snapshot) if status == "blocked" and retain_failure_snapshot else None
            return _report(status, target, results, style_import, integrity, started, template_package, failure_snapshot=snapshot)
        finally:
            writing.unlink(missing_ok=True)
            transaction.unlink(missing_ok=True)


def _preorder(render_tree: RenderTree, node_id: str):
    yield node_id
    for child_id in render_tree.nodes[node_id].children:
        yield from _preorder(render_tree, child_id)


def _compile_legacy_compatible(
    render_tree: RenderTree,
    source: Path,
    target: Path,
    *,
    template_bundle: TemplateBundle,
    style_bindings: Dict[str, Any],
    style_conflict_policy: str,
    started: float,
) -> Dict[str, Any]:
    """Retain the pre-refinement execution path when the feature is disabled."""

    shutil.copy2(source, target)
    style_import = import_template_style_dependencies(
        target,
        template_bundle.template_docx,
        style_bindings,
        conflict_policy=style_conflict_policy,
    )
    if style_import["status"] == "blocked":
        return _report("blocked", target, [], style_import, {}, started)
    document = Document(str(target))
    locator = SourceLocator(document)
    results = [
        execute_operation(operation.to_dict(), locator).to_dict()
        for node_id in _preorder(render_tree, render_tree.root_id)
        for operation in render_tree.nodes[node_id].operations
    ]
    temporary = target.with_name(f".{target.name}.writing.docx")
    template_package: Dict[str, Any] = {"status": "not_run"}
    try:
        document.save(str(temporary))
        template_package = import_template_package_authority(temporary, template_bundle.template_docx)
        if template_package["status"] == "blocked":
            return _report("blocked", target, results, style_import, {}, started, template_package)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    integrity = validate_post_render(source, target, refinement_plan=None)
    critical = [item for item in results if item["status"] in {"failed", "blocked"}]
    reviews = [item for item in results if item["status"] in {"review_required", "unsupported"}]
    status = "blocked" if critical or integrity.get("status") != "passed" else ("review_required" if reviews else "passed")
    return _report(status, target, results, style_import, integrity, started, template_package)


def _ordered_operations(render_tree: RenderTree):
    operations = [operation for node in render_tree.nodes.values() for operation in node.operations]
    by_id = {operation.operation_id: operation for operation in operations}
    indegree = {key: len(operation.depends_on) for key, operation in by_id.items()}
    children = {key: [] for key in by_id}
    for operation in operations:
        for dependency in operation.depends_on:
            if dependency in children:
                children[dependency].append(operation.operation_id)
    ready = [(_operation_order_key(operation), operation.operation_id) for operation in operations if indegree[operation.operation_id] == 0]
    heapq.heapify(ready)
    output = []
    while ready:
        _, operation_id = heapq.heappop(ready)
        operation = by_id[operation_id]
        output.append(operation)
        for child_id in children[operation.operation_id]:
            indegree[child_id] -= 1
            if indegree[child_id] == 0:
                heapq.heappush(ready, (_operation_order_key(by_id[child_id]), child_id))
    if len(output) != len(operations):
        raise DocumentEngineError(
            "RenderOperation dependency graph contains a cycle.",
            code="RENDER_OPERATION_FAILED",
            category="render",
            details={"operation_ids": sorted(key for key, value in indegree.items() if value > 0)},
        )
    return output


def _operation_order_key(operation):
    if operation.operation == "section.apply_page_setup":
        return (65, operation.source_id, 0, operation.operation_id)
    stage = {
        "base": 10,
        "component": 15,
        "bookmark": 20,
        "numbering": 30,
        "field": 40 if operation.operation in {"field.create_seq", "field.create_caption_number"} else 50,
        "toc": 60,
        "section": 70,
        "header_footer": 75,
        "table": 80,
        "image": 80,
        "formula": 80,
        "paragraph": 80,
        "appendix": 80,
        "bibliography": 80,
        "metadata": 80,
        "typography": 90,
    }.get(operation.domain, 85)
    span_start = int((operation.text_span or {}).get("start", -1))
    return (stage, operation.source_id, -span_start, operation.operation_id)


def _dependency_blocked_result(operation, failed_operation_id: str) -> Dict[str, Any]:
    return {
        "operation_id": operation.operation_id,
        "node_id": operation.node_id,
        "source_id": operation.source_id,
        "operation": operation.operation,
        "requested_value": operation.value,
        "actual_value": None,
        "status": "blocked",
        "message": f"Execution stopped after operation {failed_operation_id} failed; transaction was not published.",
        "duration_ms": 0.0,
        "error_code": "RENDER_OPERATION_FAILED",
        "expected_effects": operation.expected_effects,
        "actual_effects": {},
        "idempotency_key": operation.idempotency_key,
        "origin_intent_id": operation.origin_intent_id,
        "evidence": [{"kind": "dependency_failure", "failed_operation_id": failed_operation_id}],
        "effect_validation": {"status": "not_run", "issues": []},
    }


def _validate_effect_budget(result: Dict[str, Any]) -> Dict[str, Any]:
    expected = dict(result.get("expected_effects") or {})
    actual = dict(result.get("actual_effects") or {})
    if not expected:
        return {"status": "passed", "issues": []}
    issues = []
    for name in ("bookmark_delta", "paragraph_delta", "table_delta", "section_delta", "relationship_delta"):
        if name in actual and abs(int(actual[name])) > abs(int(expected.get(name, 0))):
            issues.append({"code": "effect_budget_exceeded", "effect": name, "expected": expected.get(name, 0), "actual": actual[name]})
    expected_fields = expected.get("field_delta", {})
    for field_type, delta in actual.get("field_delta", {}).items():
        if (
            int(delta) < 0
            and field_type in {"PAGE", "NUMPAGES", "SECTIONPAGES"}
            and _page_field_suppression_requested(result.get("requested_value"))
        ):
            continue
        if abs(int(delta)) > abs(int(expected_fields.get(field_type, 0))):
            issues.append({"code": "field_effect_budget_exceeded", "field_type": field_type, "expected": expected_fields.get(field_type, 0), "actual": delta})
    if expected.get("media_invariant", False) and actual.get("media_changed", False):
        issues.append({"code": "media_invariant_violated"})
    if expected.get("relationship_invariant", False) and actual.get("relationship_changed", False) and not expected.get("relationship_changes"):
        issues.append({"code": "relationship_invariant_violated"})
    actual_status = str((result.get("actual_value") or {}).get("status", ""))
    if expected.get("enforcement", "budget") == "exact" and actual_status != "reused":
        for name in ("bookmark_delta", "paragraph_delta", "table_delta", "section_delta", "relationship_delta"):
            expected_value = int(expected.get(name, 0))
            if expected_value and int(actual.get(name, 0)) != expected_value:
                issues.append({
                    "code": "required_effect_missing", "effect": name,
                    "expected": expected_value, "actual": int(actual.get(name, 0)),
                })
        for field_type, expected_value in expected_fields.items():
            if int(expected_value) and int(actual.get("field_delta", {}).get(field_type, 0)) != int(expected_value):
                issues.append({
                    "code": "required_field_effect_missing", "field_type": field_type,
                    "expected": int(expected_value), "actual": int(actual.get("field_delta", {}).get(field_type, 0)),
                })
    return {"status": "failed" if issues else "passed", "issues": issues}


def _page_field_suppression_requested(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    if bool(value.get("suppress_page_fields", False)):
        return True
    return any(
        isinstance(item, dict) and bool(item.get("suppress_page_fields", False))
        for item in value.get("section_overrides", [])
    )


def _report(
    status: str,
    target: Path,
    operations: list[Dict[str, Any]],
    style_import: Dict[str, Any],
    integrity: Dict[str, Any],
    started: float,
    template_package: Dict[str, Any] | None = None,
    failure_snapshot: str | None = None,
) -> Dict[str, Any]:
    return {
        "schema_version": "render-execution-report-v1",
        "mode": "inplace",
        "status": status,
        "output_docx": str(target),
        "style_import": style_import,
        "template_package_import": template_package or {"status": "not_run"},
        "operations": operations,
        "success_operations": sum(1 for item in operations if item["status"] == "success"),
        "failed_operations": sum(1 for item in operations if item["status"] in {"failed", "blocked"}),
        "review_operations": sum(1 for item in operations if item["status"] in {"review_required", "unsupported"}),
        "content_integrity": integrity,
        "failure_snapshot": failure_snapshot,
        "duration_ms": round((time.perf_counter() - started) * 1000, 3),
    }


def _retain_snapshot(document: Any, target: Path) -> str:
    document.save(str(target))
    return str(target)


def _copy_failure_snapshot(source: Path, target: Path) -> str:
    shutil.copy2(source, target)
    return str(target)
