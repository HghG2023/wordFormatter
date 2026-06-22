from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from core.json_utils import read_json, write_json
from RenderProcess.render_validator import validate_render_tree
from StructuralAnalysis.tree_validator import validate_document_tree


BLOCKING_SEVERITIES = {"error", "critical"}


def build_quality_report_from_files(
    artifacts: Dict[str, Optional[Path]],
    started_at: Optional[str] = None,
    finished_at: Optional[str] = None,
) -> Dict[str, Any]:
    raw_document = _safe_read(artifacts.get("raw_document"))
    recognize = _safe_read(artifacts.get("recognize"))
    document_tree = _safe_read(artifacts.get("document_tree"))
    render_tree = _safe_read(artifacts.get("render_tree"))
    render_report = _safe_read(artifacts.get("render_report"))

    return build_quality_report(
        artifacts=artifacts,
        raw_document=raw_document,
        recognize=recognize,
        document_tree=document_tree,
        render_tree=render_tree,
        render_report=render_report,
        started_at=started_at,
        finished_at=finished_at,
    )


def build_quality_report(
    artifacts: Dict[str, Optional[Path]],
    raw_document: Optional[Dict[str, Any]] = None,
    recognize: Optional[Dict[str, Any]] = None,
    document_tree: Optional[Dict[str, Any]] = None,
    render_tree: Optional[Dict[str, Any]] = None,
    render_report: Optional[Dict[str, Any]] = None,
    started_at: Optional[str] = None,
    finished_at: Optional[str] = None,
) -> Dict[str, Any]:
    issues: List[Dict[str, Any]] = []
    artifact_status = _artifact_status(artifacts, issues)

    metrics = {
        "paragraphs": len((raw_document or {}).get("paragraphs", [])),
        "tables": len((raw_document or {}).get("tables", [])),
        "images": len((raw_document or {}).get("images", [])),
        "formulas": len((raw_document or {}).get("formulas", [])),
        "recognized_paragraphs": len((recognize or {}).get("paragraphs", [])),
        "document_nodes": 0,
        "render_nodes": 0,
        "render_operations": 0,
        "failed_render_operations": 0,
        "review_required_nodes": 0,
    }

    if document_tree:
        for error in validate_document_tree(document_tree):
            issues.append(_issue("error", "document_tree_schema", error.get("path"), str(error)))
        metrics["document_nodes"] = sum(1 for _ in _iter_document_nodes(document_tree))
        _check_document_tree(document_tree, issues)

    if render_tree:
        for error in validate_render_tree(render_tree):
            issues.append(_issue("error", "render_tree_schema", error.get("path"), str(error)))
        render_nodes = list(_iter_render_nodes(render_tree))
        metrics["render_nodes"] = len(render_nodes)
        metrics["render_operations"] = sum(len(node.get("operations", [])) for node in render_nodes)
        _check_render_tree(render_tree, issues)

    if recognize:
        review_nodes = _find_low_confidence_nodes(recognize)
        metrics["review_required_nodes"] = len(review_nodes)
        issues.extend(review_nodes)

    if render_report:
        metrics["failed_render_operations"] = int(render_report.get("failed_operations", 0) or 0)
        for error in render_report.get("errors", []):
            issues.append(
                _issue(
                    "error",
                    "render_operation_failed",
                    error.get("node_id"),
                    error.get("message") or str(error),
                    operation=error.get("op"),
                )
            )

    counts = Counter(issue["severity"] for issue in issues)
    blocking = sum(counts.get(severity, 0) for severity in BLOCKING_SEVERITIES)
    status = "blocked" if blocking else ("review_required" if issues else "passed")

    return {
        "version": "quality-report-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "started_at": started_at,
        "finished_at": finished_at,
        "status": status,
        "blocking_issue_count": blocking,
        "issue_count": len(issues),
        "issue_summary": dict(counts),
        "metrics": metrics,
        "artifacts": artifact_status,
        "issues": issues,
    }


def write_quality_report(report: Dict[str, Any], json_path: Path, html_path: Optional[Path] = None) -> None:
    write_json(str(json_path), report)
    if html_path:
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(_render_html(report), encoding="utf-8")


def _safe_read(path: Optional[Path]) -> Optional[Dict[str, Any]]:
    if not path or not path.exists():
        return None
    try:
        data = read_json(str(path))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _artifact_status(artifacts: Dict[str, Optional[Path]], issues: List[Dict[str, Any]]) -> Dict[str, Any]:
    required = {"raw_document", "recognize", "document_tree", "render_tree", "styled_docx"}
    status: Dict[str, Any] = {}
    for name, path in artifacts.items():
        exists = bool(path and Path(path).exists())
        status[name] = {
            "path": str(path) if path else None,
            "exists": exists,
            "bytes": Path(path).stat().st_size if exists else 0,
        }
        if name in required and not exists:
            issues.append(_issue("error", "artifact_missing", name, f"Required artifact is missing: {name}"))
    return status


def _check_document_tree(tree: Dict[str, Any], issues: List[Dict[str, Any]]) -> None:
    for audit in tree.get("audit_log", []):
        severity = audit.get("level", "warning")
        issues.append(
            _issue(
                severity,
                audit.get("code", "document_tree_audit"),
                audit.get("node_id"),
                audit.get("message", "DocumentTree audit entry."),
            )
        )

    for node in _iter_document_nodes(tree):
        is_generated = bool(node.get("attrs", {}).get("generated"))
        if node.get("type") not in {"body", "section", "list"} and not is_generated and not node.get("source_refs"):
            issues.append(_issue("warning", "missing_source_refs", node.get("id"), "Node has no source trace."))


def _check_render_tree(render_tree: Dict[str, Any], issues: List[Dict[str, Any]]) -> None:
    caption_library = render_tree.get("caption_library", {})
    for caption in caption_library.get("captions", []):
        if not caption.get("caption_node_id") or not caption.get("target_node_id"):
            issues.append(_issue("warning", "caption_binding_incomplete", caption.get("caption_node_id"), "Caption binding is incomplete."))

    for node in _iter_render_nodes(render_tree):
        if not node.get("style_name") and not node.get("operations"):
            issues.append(_issue("warning", "render_node_no_style_or_operation", node.get("id"), "Render node has no style or operation."))
        if node.get("render_type") in {"heading", "paragraph"} and not node.get("source_refs"):
            issues.append(_issue("error", "render_node_untraceable", node.get("id"), "Text render node has no source reference."))


def _find_low_confidence_nodes(recognize: Dict[str, Any]) -> List[Dict[str, Any]]:
    issues = []
    for paragraph in recognize.get("paragraphs", []):
        confidence = paragraph.get("confidence")
        if confidence is not None and confidence < 0.7:
            issues.append(
                _issue(
                    "warning",
                    "low_confidence_recognition",
                    paragraph.get("index"),
                    "Recognition confidence is below review threshold.",
                    confidence=confidence,
                )
            )
    return issues


def _iter_document_nodes(tree: Dict[str, Any]) -> Iterable[Dict[str, Any]]:
    for section in tree.get("sections", []):
        body = section.get("body")
        if isinstance(body, dict):
            yield from _walk_node(body)


def _iter_render_nodes(render_tree: Dict[str, Any]) -> Iterable[Dict[str, Any]]:
    for section in render_tree.get("sections", []):
        for node in section.get("body", []):
            yield from _walk_node(node)


def _walk_node(node: Dict[str, Any]) -> Iterable[Dict[str, Any]]:
    yield node
    for child in node.get("children", []) or []:
        yield from _walk_node(child)


def _has_sibling_caption(node: Dict[str, Any]) -> bool:
    return bool(node.get("attrs", {}).get("caption_ref"))


def _issue(severity: str, code: str, node_id: Any, message: str, **extra: Any) -> Dict[str, Any]:
    data = {
        "severity": severity,
        "code": code,
        "node_id": node_id,
        "message": message,
    }
    data.update({k: v for k, v in extra.items() if v is not None})
    return data


def _render_html(report: Dict[str, Any]) -> str:
    metrics_rows = "\n".join(
        f"<tr><th>{escape(str(key))}</th><td>{escape(str(value))}</td></tr>"
        for key, value in report.get("metrics", {}).items()
    )
    issue_rows = "\n".join(
        "<tr>"
        f"<td>{escape(str(issue.get('severity', '')))}</td>"
        f"<td>{escape(str(issue.get('code', '')))}</td>"
        f"<td>{escape(str(issue.get('node_id', '')))}</td>"
        f"<td>{escape(str(issue.get('message', '')))}</td>"
        "</tr>"
        for issue in report.get("issues", [])
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Quality Report</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 32px; color: #1f2933; }}
    h1, h2 {{ margin-bottom: 8px; }}
    table {{ border-collapse: collapse; width: 100%; margin: 16px 0 28px; }}
    th, td {{ border: 1px solid #d7dde5; padding: 8px 10px; text-align: left; vertical-align: top; }}
    th {{ background: #f3f6f8; }}
    .status {{ display: inline-block; padding: 4px 10px; border-radius: 4px; background: #e8eef5; }}
  </style>
</head>
<body>
  <h1>Quality Report</h1>
  <p>Status: <span class="status">{escape(str(report.get("status")))}</span></p>
  <p>Generated at: {escape(str(report.get("generated_at")))}</p>
  <h2>Metrics</h2>
  <table>{metrics_rows}</table>
  <h2>Issues</h2>
  <table>
    <tr><th>Severity</th><th>Code</th><th>Node</th><th>Message</th></tr>
    {issue_rows}
  </table>
</body>
</html>
"""
