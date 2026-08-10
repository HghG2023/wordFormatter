from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any, Dict

from document_engine.refinement.contracts import RefinementPlan
from document_engine.refinement.native_inventory import build_native_word_inventory


_ERROR_TEXT = re.compile(r"错误！|Error!\s*(?:Reference source not found|Bookmark not defined)", re.IGNORECASE)


def validate_fields(
    path: str | Path,
    plan: RefinementPlan,
    field_update_report: Dict[str, Any],
    *,
    baseline_docx: str | Path | None = None,
) -> Dict[str, Any]:
    inventory = build_native_word_inventory(path, source_sha256=plan.source_sha256, tree_hash=plan.tree_hash, template_hash=plan.template_hash, config_hash=plan.config_hash)
    issues = _field_integrity_issues(path, inventory, policy=plan.quality_policy)
    if baseline_docx is not None:
        baseline_inventory = build_native_word_inventory(baseline_docx)
        baseline_signatures = {
            _issue_signature(issue)
            for issue in _field_integrity_issues(baseline_docx, baseline_inventory, policy=plan.quality_policy)
        }
        for issue in issues:
            if _issue_signature(issue) in baseline_signatures:
                issue.update(
                    severity="review",
                    blocking=False,
                    preexisting=True,
                    message="The source document already contained this field issue; the output did not introduce or worsen it.",
                )
    freshness = str(field_update_report.get("freshness", field_update_report.get("status", "skipped")))
    require_fresh = bool(field_update_report.get("require_fresh_results", False))
    if require_fresh and freshness != "fresh":
        issues.append({"code": "fresh_field_results_required", "freshness": freshness, "severity": "error", "blocking": True})
    blocking = any(item["blocking"] for item in issues)
    return {
        "schema_version": "field-validation-report-v1",
        "source_sha256": plan.source_sha256,
        "tree_hash": plan.tree_hash,
        "template_hash": plan.template_hash,
        "config_hash": plan.config_hash,
        "status": "failed" if blocking else "review_required" if issues else "passed",
        "freshness": freshness,
        "logical_field_count": len(inventory.fields),
        "field_counts": _counts(item.field_type for item in inventory.fields),
        "bookmark_count": len(inventory.bookmarks),
        "issues": issues,
    }


def _field_integrity_issues(path: str | Path, inventory, *, policy: Dict[str, Any] | None = None) -> list[Dict[str, Any]]:
    policy = dict(policy or {})

    def issue(code: str, gate: str, **details: Any) -> Dict[str, Any]:
        blocking = bool(policy.get(gate, True))
        return {"code": code, **details, "severity": "error" if blocking else "review", "blocking": blocking}

    issues: list[Dict[str, Any]] = []
    for field in inventory.fields:
        if field.broken:
            issues.append(issue("broken_complex_field", "fail_on_package_damage", field_id=field.field_id))
        if field.field_type in {"REF", "PAGEREF"}:
            pieces = field.normalized_instruction.split()
            target = pieces[1] if len(pieces) > 1 else ""
            if target and target not in {item.name for item in inventory.bookmarks}:
                issues.append(issue("broken_reference_target", "fail_on_broken_reference", field_id=field.field_id, target=target))
    duplicate_names = _duplicates(item.name for item in inventory.bookmarks)
    duplicate_ids = _duplicates(item.bookmark_id for item in inventory.bookmarks)
    for value in duplicate_names:
        issues.append(issue("duplicate_bookmark_name", "fail_on_duplicate_bookmark", name=value))
    for value in duplicate_ids:
        issues.append(issue("duplicate_bookmark_id", "fail_on_duplicate_bookmark", bookmark_id=value))
    with zipfile.ZipFile(path) as archive:
        error_parts = []
        for part_name in archive.namelist():
            if not part_name.startswith("word/") or not part_name.endswith(".xml"):
                continue
            text = archive.read(part_name).decode("utf-8", errors="ignore")
            if _ERROR_TEXT.search(text):
                error_parts.append(part_name)
        if error_parts:
            issues.append(issue("field_error_result_text", "fail_on_field_error_text", parts=sorted(error_parts)))
    return issues


def _issue_signature(issue: Dict[str, Any]) -> tuple:
    code = str(issue.get("code", ""))
    if code == "broken_reference_target":
        return (code, str(issue.get("target", "")))
    if code == "duplicate_bookmark_name":
        return (code, str(issue.get("name", "")))
    if code == "duplicate_bookmark_id":
        return (code, str(issue.get("bookmark_id", "")))
    if code == "field_error_result_text":
        return (code, tuple(issue.get("parts", [])))
    return (code, str(issue.get("field_id", "")))


def _duplicates(values):
    seen, duplicates = set(), set()
    for value in values:
        if value in seen:
            duplicates.add(value)
        seen.add(value)
    return sorted(duplicates)


def _counts(values):
    output = {}
    for value in values:
        output[value] = output.get(value, 0) + 1
    return dict(sorted(output.items()))
