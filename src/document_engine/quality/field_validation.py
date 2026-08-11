from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any, Dict

from lxml import etree

from document_engine.refinement.contracts import RefinementPlan
from document_engine.refinement.native_inventory import build_native_word_inventory
from document_engine.utils.wml_text import is_wml, visible_text, visible_token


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
            if _issue_signature(issue) in baseline_signatures and issue.get("code") not in {
                "caption_number_invalid", "empty_fresh_field_result", "duplicate_seq_for_caption_bookmark",
            }:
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
    if freshness == "fresh":
        issues.extend(_semantic_field_issues(path, plan.quality_policy))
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


def _semantic_field_issues(path: str | Path, policy: Dict[str, Any] | None = None) -> list[Dict[str, Any]]:
    policy = dict(policy or {})
    blocking = bool(policy.get("fail_on_field_error_text", True))
    issues: list[Dict[str, Any]] = []
    with zipfile.ZipFile(path) as archive:
        part_names = sorted(
            name for name in archive.namelist()
            if name == "word/document.xml" or re.fullmatch(r"word/(?:header|footer)\d+\.xml", name)
        )
        for part_name in part_names:
            root = etree.fromstring(archive.read(part_name))
            paragraphs = [node for node in root.iter() if is_wml(node, "p")]
            for paragraph_index, paragraph in enumerate(paragraphs):
                fields = _paragraph_fields(paragraph)
                text = visible_text(paragraph)
                if any(field["field_type"] == "SEQ" for field in fields) and re.search(
                    r"(?:图|表|公式|Figure|Table|Equation)\s*0(?:[-.．]\d+)+", text, re.IGNORECASE,
                ):
                    issues.append({
                        "code": "caption_number_invalid", "part_name": part_name,
                        "paragraph_index": paragraph_index, "severity": "error" if blocking else "review",
                        "blocking": blocking,
                    })
                for field in fields:
                    if field["field_type"] in {"SEQ", "REF", "PAGEREF", "PAGE", "TOC"} and not str(field["result"]).strip():
                        issues.append({
                            "code": "empty_fresh_field_result", "part_name": part_name,
                            "paragraph_index": paragraph_index, "field_type": field["field_type"],
                            "severity": "error" if blocking else "review", "blocking": blocking,
                        })
                bookmark_names = [
                    str(next((value for key, value in node.attrib.items() if etree.QName(key).localname == "name"), ""))
                    for node in paragraph.iter() if is_wml(node, "bookmarkStart")
                ]
                seq_count = sum(1 for field in fields if field["field_type"] == "SEQ")
                for name in bookmark_names:
                    if name.startswith("wf_") and seq_count > 1:
                        issues.append({
                            "code": "duplicate_seq_for_caption_bookmark", "part_name": part_name,
                            "paragraph_index": paragraph_index, "bookmark_name": name,
                            "seq_count": seq_count, "severity": "error", "blocking": True,
                        })
    return issues


def _paragraph_fields(paragraph: Any) -> list[Dict[str, str]]:
    fields: list[Dict[str, str]] = []
    stack: list[Dict[str, Any]] = []
    for node in paragraph.iter():
        if is_wml(node, "fldSimple"):
            instruction = str(next((value for key, value in node.attrib.items() if etree.QName(key).localname == "instr"), ""))
            fields.append({
                "field_type": instruction.strip().split(" ", 1)[0].upper(),
                "instruction": " ".join(instruction.split()), "result": visible_text(node),
            })
            continue
        if is_wml(node, "fldChar"):
            kind = str(next((value for key, value in node.attrib.items() if etree.QName(key).localname == "fldCharType"), "")).casefold()
            if kind == "begin":
                stack.append({"instruction": [], "result": [], "separate": False})
            elif kind == "separate" and stack:
                stack[-1]["separate"] = True
            elif kind == "end" and stack:
                frame = stack.pop()
                instruction = " ".join("".join(frame["instruction"]).split())
                fields.append({
                    "field_type": instruction.split(" ", 1)[0].upper(),
                    "instruction": instruction, "result": "".join(frame["result"]),
                })
            continue
        if is_wml(node, "instrText") and stack:
            stack[-1]["instruction"].append(node.text or "")
            continue
        token = visible_token(node)
        if token is not None and stack and stack[-1]["separate"]:
            stack[-1]["result"].append(token)
    return fields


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
