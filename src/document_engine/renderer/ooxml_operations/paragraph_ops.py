from __future__ import annotations

from typing import Any, Dict

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches
from lxml import etree

from document_engine.renderer.operation_executor import _apply_exact_style
from document_engine.renderer.source_locator import SourceLocator

from .base import execute_safely, first_source_ref


class ParagraphOperationHandler:
    capabilities = frozenset({"formula.layout", "paragraph.pagination", "style.semantic", "paragraph.hanging_indent", "numbering.appendix", "bibliography.audit"})
    composable = True

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            if not isinstance(locator_or_indexes, SourceLocator):
                raise ValueError("Paragraph operations require SourceLocator")
            paragraph = locator_or_indexes.resolve(first_source_ref(operation), expected_kind="paragraph", verify_fingerprint=False)
            value = dict(operation.get("value") or {})
            name = str(operation.get("operation", ""))
            actual: dict[str, Any] = {"status": "written"}
            style_binding = value.get("style_binding")
            if style_binding:
                actual["style"] = _apply_exact_style(paragraph, style_binding)
            if name == "formula.format":
                paragraph.alignment = {
                    "left": WD_ALIGN_PARAGRAPH.LEFT,
                    "center": WD_ALIGN_PARAGRAPH.CENTER,
                    "right": WD_ALIGN_PARAGRAPH.RIGHT,
                }[str(value.get("alignment", "center"))]
                paragraph.paragraph_format.keep_together = bool(value.get("keep_together", True))
                actual.update({"alignment": str(value.get("alignment", "center")), "keep_together": paragraph.paragraph_format.keep_together})
            elif name == "paragraph.format_semantic":
                paragraph.paragraph_format.keep_together = bool(value.get("keep_together", False))
                actual["keep_together"] = paragraph.paragraph_format.keep_together
                if value.get("keep_with_next") is not None:
                    paragraph.paragraph_format.keep_with_next = bool(value["keep_with_next"])
                    actual["keep_with_next"] = paragraph.paragraph_format.keep_with_next
            elif name == "appendix.format_heading":
                paragraph.paragraph_format.page_break_before = bool(value.get("page_break_before", True))
                paragraph.paragraph_format.keep_with_next = True
                from .numbering_ops import _apply_num_pr, _ensure_numbering

                fallback = dict(value.get("fallback_numbering") or {})
                marker = f"WordFormatter Appendix {value.get('scheme', 'alpha_decimal')} {fallback}"
                levels = {str(index): ({**fallback} if index == 1 else {}) for index in range(1, 10)}
                num_id, created = _ensure_numbering(
                    locator_or_indexes, marker, heading=True, appendix=True, levels=levels,
                )
                level = max(0, min(8, int(value.get("level", 1)) - 1))
                _apply_num_pr(paragraph._p, num_id, level)
                toc_level = level if bool(value.get("include_in_toc", True)) else 9
                _set_outline_level(paragraph._p, toc_level)
                actual.update({
                    "page_break_before": paragraph.paragraph_format.page_break_before,
                    "keep_with_next": True, "num_id": num_id, "level": level,
                    "outline_level": toc_level, "numbering_definition_created": created,
                })
            elif name == "bibliography.format_entry":
                paragraph.paragraph_format.left_indent = Inches(float(value.get("hanging_indent_inches", 0.25)))
                paragraph.paragraph_format.first_line_indent = Inches(-float(value.get("hanging_indent_inches", 0.25)))
                actual["hanging_indent_inches"] = float(value.get("hanging_indent_inches", 0.25))
            return actual, {"style_changed": bool(style_binding), "layout_changed": True}, [{"kind": "paragraph", "operation": name, **actual}]

        return execute_safely(operation, run)


def _set_outline_level(paragraph: Any, value: int) -> None:
    ppr = paragraph.get_or_add_pPr()
    node = next((child for child in ppr if etree.QName(child).localname == "outlineLvl"), None)
    if node is None:
        node = OxmlElement("w:outlineLvl")
        ppr.append(node)
    node.set(qn("w:val"), str(max(0, min(9, int(value)))))
