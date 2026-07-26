from __future__ import annotations

from typing import Dict, Iterable, List

from .anchor_mapping import StyleAnchor, StyleAnchorMapping
from .errors import ValidationIssue
from .models import ScanSummary

SUPPORTED_COPY_MODES = {"apply_paragraph_style", "apply_table_style"}
MIN_CONFIDENCE = {
    "explicit_marker": 1.0,
    "anchor_table": 1.0,
    "user_hint": 0.95,
    "ai_content": 0.70,
    "content_semantics": 0.65,
    "content_rule": 0.85,
    "frequency_used": 0.85,
    "style_definition_fallback": 0.70,
    "rule_detected": 0.85,
    "ai_candidate": 0.90,
}


class AnchorValidator:
    def validate(self, mapping: StyleAnchorMapping, scan: ScanSummary) -> Dict[str, object]:
        issues: List[ValidationIssue] = []
        required = list(mapping.required_semantic_ids)
        for semantic_id in required:
            if semantic_id not in mapping.anchors:
                issues.append(ValidationIssue("ANCHOR_REQUIRED_MISSING", "必需锚点缺失。", semantic_id=semantic_id))
        for anchor in mapping.anchors.values():
            issues.extend(self._validate_anchor(anchor, scan))
        mapped_total = sum(1 for semantic_id in required if semantic_id in mapping.anchors)
        errors = [issue.to_dict() for issue in issues if issue.severity == "error"]
        warnings = [issue.to_dict() for issue in issues if issue.severity == "warning"]
        return {
            "valid": not errors,
            "errors": errors,
            "warnings": warnings,
            "coverage": {
                "required_total": len(required),
                "mapped_total": mapped_total,
                "coverage_rate": mapped_total / len(required) if required else 1.0,
                "discovered_total": len(mapping.anchors),
            },
        }

    def _validate_anchor(self, anchor: StyleAnchor, scan: ScanSummary) -> List[ValidationIssue]:
        issues: List[ValidationIssue] = []
        if anchor.copy_mode not in SUPPORTED_COPY_MODES:
            issues.append(ValidationIssue("COPY_MODE_UNSUPPORTED", f"复制模式不支持: {anchor.copy_mode}", semantic_id=anchor.semantic_id))
        threshold = MIN_CONFIDENCE.get(anchor.source, 0.85)
        if anchor.confidence < threshold:
            issues.append(
                ValidationIssue(
                    "ANCHOR_CONFIDENCE_LOW",
                    f"锚点置信度低于阈值: {anchor.confidence} < {threshold}",
                    semantic_id=anchor.semantic_id,
                )
            )
        if anchor.anchor_type == "paragraph":
            if not self._paragraph_exists(anchor, scan):
                issues.append(ValidationIssue("ANCHOR_PARAGRAPH_NOT_FOUND", "段落锚点不存在。", semantic_id=anchor.semantic_id))
            if not anchor.style_id and not anchor.style_name:
                issues.append(ValidationIssue("ANCHOR_STYLE_REF_INVALID", "段落锚点缺少可复制样式引用。", "warning", anchor.semantic_id))
            elif not self._style_exists(anchor, scan):
                issues.append(ValidationIssue("ANCHOR_STYLE_REF_INVALID", "锚点样式引用未在 styles.xml 中找到。", semantic_id=anchor.semantic_id))
        elif anchor.anchor_type == "table":
            if anchor.table_index is None or anchor.table_index < 0 or anchor.table_index >= scan.table_count:
                issues.append(ValidationIssue("ANCHOR_TABLE_NOT_FOUND", "表格锚点不存在。", semantic_id=anchor.semantic_id))
            if not anchor.style_id and not anchor.style_name:
                issues.append(ValidationIssue("ANCHOR_STYLE_REF_INVALID", "表格锚点缺少可复制样式引用。", semantic_id=anchor.semantic_id))
            elif not self._style_exists(anchor, scan):
                issues.append(ValidationIssue("ANCHOR_STYLE_REF_INVALID", "表格锚点样式引用未在 styles.xml 中找到。", semantic_id=anchor.semantic_id))
        elif anchor.anchor_type == "style":
            if not anchor.style_id and not anchor.style_name:
                issues.append(ValidationIssue("ANCHOR_STYLE_REF_INVALID", "样式定义锚点缺少样式引用。", semantic_id=anchor.semantic_id))
            elif not self._style_exists(anchor, scan):
                issues.append(ValidationIssue("ANCHOR_STYLE_REF_INVALID", "样式定义锚点未在 styles.xml 中找到。", semantic_id=anchor.semantic_id))
        else:
            issues.append(ValidationIssue("ANCHOR_TYPE_UNSUPPORTED", f"锚点类型不支持: {anchor.anchor_type}", semantic_id=anchor.semantic_id))
        return issues

    def _paragraph_exists(self, anchor: StyleAnchor, scan: ScanSummary) -> bool:
        if anchor.table_index is not None:
            for table in scan.tables:
                if table.table_index != anchor.table_index:
                    continue
                for paragraph in table.cell_paragraphs:
                    if (
                        paragraph.row_index == anchor.row_index
                        and paragraph.cell_index == anchor.cell_index
                        and paragraph.paragraph_index == anchor.paragraph_index
                    ):
                        return True
            return False
        return anchor.paragraph_index is not None and 0 <= anchor.paragraph_index < scan.paragraph_count

    def _style_exists(self, anchor: StyleAnchor, scan: ScanSummary) -> bool:
        style_ids = {style.style_id for style in scan.styles}
        style_names = {style.name for style in scan.styles}
        return bool((anchor.style_id and anchor.style_id in style_ids) or (anchor.style_name and anchor.style_name in style_names))
