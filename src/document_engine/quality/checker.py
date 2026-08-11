from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, List

from document_engine.render_tree.schema import RenderTree
from document_engine.render_tree.validator import validate_render_tree
from document_engine.template.profile import TemplateProfile
from document_engine.template.style_binding_resolver import required_semantic_roles
from document_engine.template.validator import validate_template_profile
from document_engine.tree.schema import DocumentTree
from document_engine.tree.validator import validate_document_tree


@dataclass
class QualityIssue:
    issue_id: str
    severity: str
    node_id: str | None
    source_ref: Any
    message: str
    suggestion: str
    blocking: bool = False
    metadata: Dict[str, Any] | None = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class QualityChecker:
    def check(
        self,
        document_tree: DocumentTree,
        render_tree: RenderTree,
        template_profile: TemplateProfile,
        recognition: Dict[str, Any] | None = None,
        render_report: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        issues: List[QualityIssue] = []
        counter = 1

        def add(severity: str, node_id: str | None, source_ref: Any, message: str, suggestion: str, blocking: bool = False, **metadata: Any) -> None:
            nonlocal counter
            issues.append(QualityIssue(f"Q{counter:04d}", severity, node_id, source_ref, message, suggestion, blocking, metadata or None))
            counter += 1

        for issue in validate_document_tree(document_tree):
            add("error", str(issue.get("node_id")), None, f"DocumentTree validation failed: {issue}", "Inspect tree builder output.", True)
        for issue in validate_render_tree(render_tree):
            add("error", str(issue.get("node_id")), None, f"RenderTree validation failed: {issue}", "Inspect render tree builder output.", True)
        fail_on_missing_style = bool(template_profile.validation_rules.get("fail_on_missing_style", False))
        used_style_roles = set(required_semantic_roles(document_tree))
        bound_style_roles = {
            str(binding.get("semantic_role", ""))
            for binding in render_tree.style_bindings.get("bindings", [])
            if isinstance(binding, dict)
        }
        for issue in validate_template_profile(template_profile):
            if issue["style_key"] not in used_style_roles or issue["style_key"] in bound_style_roles:
                continue
            severity = "error" if fail_on_missing_style else issue["severity"]
            add(severity, None, None, f"Template style missing: {issue['style_key']}", "Add the style mapping to template_profile.json.", fail_on_missing_style)

        for audit in document_tree.audit_log + render_tree.audit_log:
            add(audit.get("severity", "warning"), audit.get("node_id"), audit.get("source_ref"), audit.get("message", audit.get("code", "audit")), "Review the audit entry.", audit.get("severity") in {"error", "critical"}, code=audit.get("code"))

        capability_report = render_tree.config.get("capability_report", {})
        for feature in capability_report.get("unsupported_requested_features", []):
            add(
                "warning",
                None,
                None,
                f"Requested template feature is unsupported: {feature}",
                "Disable the feature or use an implementation that provides an executor for it.",
                False,
                feature=feature,
                code="UNSUPPORTED_PROFILE_FEATURE",
            )

        if recognition:
            for item in recognition.get("review_list", []):
                add("warning", None, item.get("source_ref"), "Low confidence recognition result.", "Review and correct node type if needed.", False, confidence=item.get("confidence"))

        for node in document_tree.nodes.values():
            if node.metadata.get("review_required"):
                add(
                    "warning",
                    node.node_id,
                    _first_ref(node.source_refs),
                    "Semantic decision requires review.",
                    "Review the recorded decision and repair reasons.",
                    False,
                    review_reasons=node.metadata.get("review_reasons", []),
                )
            if node.node_type in {"figure", "table", "formula"} and not (
                node.metadata.get("caption_node_ids") or node.metadata.get("caption_node_id")
            ):
                add("warning", node.node_id, _first_ref(node.source_refs), f"{node.node_type} is missing a bound caption.", "Add or correct the nearby caption.")

        for reference in render_tree.references:
            if not reference.get("resolved"):
                add(
                    "warning",
                    str(reference.get("source_node_id")),
                    None,
                    f"Cross-reference could not be resolved uniquely: {reference.get('text')}",
                    "Add or correct the target heading/caption so the reference has exactly one target.",
                    False,
                    reference=reference,
                )

        if render_report:
            style_copy = render_report.get("style_import") or render_report.get("style_copy") or {}
            if style_copy.get("status") in {"failed", "partial"}:
                add(
                    "error" if style_copy.get("status") == "failed" else "warning",
                    None,
                    None,
                    f"Template style copy {style_copy.get('status')}: {style_copy.get('message', '')}",
                    "Verify template DOCX and style mappings.",
                    style_copy.get("status") == "failed",
                    backend=style_copy.get("backend"),
                    failed_styles=style_copy.get("failed_styles") or style_copy.get("missing_dependencies"),
                )
            elif style_copy.get("status") == "blocked":
                add(
                    "error",
                    None,
                    None,
                    "Template style import was blocked.",
                    "Resolve style id, dependency, or numbering conflicts before delivery.",
                    True,
                    conflicts=style_copy.get("conflicts"),
                    missing_dependencies=style_copy.get("missing_dependencies"),
                )
            for result in render_report.get("operations", []):
                source_ref = result.get("source_id") or _first_ref(result.get("source_refs", []))
                if result.get("status") in {"failed", "blocked"}:
                    add("error", result.get("node_id"), source_ref, f"Render operation failed: {result.get('message')}", "Inspect the source reference, exact style binding, and operation preconditions.", True, operation=result.get("operation"), error_code=result.get("error_code"))
                elif result.get("status") in {"unsupported", "review_required"}:
                    add("warning", result.get("node_id"), source_ref, f"Render operation requires review: {result.get('operation')}", "Review the operation result before delivery.")
            integrity = render_report.get("content_integrity") or {}
            for issue in integrity.get("issues", []):
                add(
                    "error",
                    None,
                    None,
                    f"Content integrity check failed: {issue.get('code')}",
                    "Compare the source and output DOCX packages and resolve the protected-content change.",
                    bool(issue.get("blocking", True)),
                    integrity_issue=issue,
                )

        issue_dicts = [issue.to_dict() for issue in issues]
        return {
            "version": "quality-report-v1",
            "status": "blocked" if any(issue.blocking for issue in issues) else ("review_required" if issues else "passed"),
            "blocking_issue_count": sum(1 for issue in issues if issue.blocking),
            "issue_count": len(issues),
            "issues": issue_dicts,
            "metrics": {
                "raw_recognition_results": _recognition_count(recognition),
                "document_nodes": len(document_tree.nodes),
                "render_nodes": len(render_tree.nodes),
                "render_operations": sum(len(node.operations) for node in render_tree.nodes.values()),
                "caption_bindings": len(render_tree.caption_library),
                "references": len(render_tree.references),
                "resolved_references": sum(1 for item in render_tree.references if item.get("resolved")),
                "unresolved_references": sum(1 for item in render_tree.references if not item.get("resolved")),
                "source_traceability_rate": _traceability_rate(document_tree),
            },
        }


def _first_ref(source_refs: List[Any]) -> Any:
    return source_refs[0] if source_refs else None


def _traceability_rate(document_tree: DocumentTree) -> float:
    nodes = [node for node in document_tree.nodes.values() if node.node_id != document_tree.root_id]
    if not nodes:
        return 1.0
    return round(sum(1 for node in nodes if node.source_refs) / len(nodes), 6)


def _recognition_count(recognition: Dict[str, Any] | None) -> int:
    if not recognition:
        return 0
    values = recognition.get("results")
    if values is None:
        values = recognition.get("decisions", [])
    return len(values)
