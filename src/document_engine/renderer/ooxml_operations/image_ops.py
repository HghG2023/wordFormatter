from __future__ import annotations

from typing import Any, Dict

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt
from lxml import etree

from document_engine.renderer.operation_executor import _resize_images
from document_engine.renderer.source_locator import SourceLocator

from .base import execute_safely, first_source_ref


class ImageOperationHandler:
    capabilities = frozenset({"image.resize", "image.dpi.audit"})
    composable = True

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            if not isinstance(locator_or_indexes, SourceLocator):
                raise ValueError("Image operations require SourceLocator")
            target = locator_or_indexes.resolve(first_source_ref(operation), expected_kind="figure_container", verify_fingerprint=False)
            value = dict(operation.get("value") or {})
            if not value.get("preserve_aspect_ratio", True):
                raise ValueError("Image fit may not disable aspect-ratio preservation")
            actual = _resize_images(target, value)
            alignment = str(value.get("alignment", "preserve"))
            if alignment != "preserve":
                target.alignment = {
                    "left": WD_ALIGN_PARAGRAPH.LEFT,
                    "center": WD_ALIGN_PARAGRAPH.CENTER,
                    "right": WD_ALIGN_PARAGRAPH.RIGHT,
                }[alignment]
            for key in ("space_before_pt", "space_after_pt"):
                if value.get(key) is not None:
                    setattr(target.paragraph_format, key.removesuffix("_pt"), Pt(float(value[key])))
            if value.get("keep_with_next") is not None:
                target.paragraph_format.keep_with_next = bool(value["keep_with_next"])
            height_change = _release_exact_height_for_inline(target, value)
            actual.update({
                "preset": value.get("preset", "document"), "alignment": alignment,
                "space_before_pt": value.get("space_before_pt"), "space_after_pt": value.get("space_after_pt"),
                "keep_with_next": value.get("keep_with_next"),
                "paragraph_height": height_change,
            })
            layout_changed = actual["extent_elements_resized"] > 0 or alignment != "preserve" or any(
                value.get(key) is not None for key in ("space_before_pt", "space_after_pt", "keep_with_next")
            ) or height_change["changed"]
            return actual, {"media_changed": False, "relationship_changed": False, "layout_changed": layout_changed}, [{"kind": "image", **actual}]

        return execute_safely(operation, run)


def _release_exact_height_for_inline(paragraph: Any, value: Dict[str, Any]) -> Dict[str, Any]:
    policy = str(value.get("paragraph_height_policy", "release_exact_for_inline"))
    inline_count = sum(1 for node in paragraph._p.iter() if etree.QName(node).localname == "inline")
    floating_count = sum(1 for node in paragraph._p.iter() if etree.QName(node).localname == "anchor")
    result = {
        "policy": policy,
        "inline_count": inline_count,
        "floating_count": floating_count,
        "changed": False,
        "before": None,
        "after": None,
    }
    if policy != "release_exact_for_inline" or inline_count == 0 or floating_count:
        return result
    ppr = paragraph._p.get_or_add_pPr()
    spacing = next((child for child in ppr if etree.QName(child).localname == "spacing"), None)
    if spacing is None or str(spacing.get(qn("w:lineRule"), "")).casefold() != "exact":
        return result
    result["before"] = {
        "line_rule": spacing.get(qn("w:lineRule")),
        "line": spacing.get(qn("w:line")),
    }
    # Auto line spacing expands to the inline object's height.  Retain a
    # normal single-line baseline for text-only rendering engines.
    spacing.set(qn("w:lineRule"), "auto")
    spacing.set(qn("w:line"), "240")
    result["changed"] = True
    result["after"] = {"line_rule": "auto", "line": "240"}
    return result
