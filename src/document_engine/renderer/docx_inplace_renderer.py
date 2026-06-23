from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Dict

from docx import Document

from document_engine.render_tree.schema import RenderTree
from document_engine.template.profile import TemplateBundle

from .operation_executor import execute_operation
from .style_copy import copy_template_styles_into_docx


class DocxInPlaceRenderer:
    def render(
        self,
        render_tree: RenderTree,
        input_docx: str | Path,
        output_docx: str | Path,
        template_bundle: TemplateBundle | None = None,
    ) -> Dict[str, Any]:
        source = Path(input_docx)
        target = Path(output_docx)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)

        style_copy_report = {"status": "skipped", "message": "JSON-only template or no template bundle.", "copied_styles": [], "failed_styles": []}
        if template_bundle and template_bundle.source_type == "docx-bundle":
            style_copy_report = copy_template_styles_into_docx(
                target,
                template_bundle.template_docx,
                _style_candidates(template_bundle),
            )
        elif template_bundle and template_bundle.source_type == "template-repository":
            style_copy_report = copy_template_styles_into_docx(target, template_bundle.template_docx, _style_candidates(template_bundle))

        document = Document(str(target))
        indexes = {f"paragraph:{index}": paragraph for index, paragraph in enumerate(document.paragraphs)}
        indexes.update({f"table:{index}": table for index, table in enumerate(document.tables)})
        results = []
        for node_id in _preorder(render_tree, render_tree.root_id):
            node = render_tree.nodes[node_id]
            for operation in node.operations:
                results.append(execute_operation(operation.to_dict(), indexes).to_dict())
        document.save(str(target))
        return _report(results, mode="inplace", output_docx=str(target), style_copy_report=style_copy_report)


def _preorder(render_tree: RenderTree, node_id: str):
    yield node_id
    for child_id in render_tree.nodes[node_id].children:
        yield from _preorder(render_tree, child_id)


def _report(results: list[Dict[str, Any]], mode: str, output_docx: str, style_copy_report: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "version": "render-report-v1",
        "mode": mode,
        "output_docx": output_docx,
        "style_copy": style_copy_report,
        "success_operations": sum(1 for result in results if result["status"] == "success"),
        "failed_operations": sum(1 for result in results if result["status"] == "failed"),
        "skipped_operations": sum(1 for result in results if result["status"] == "skipped"),
        "unsupported_operations": sum(1 for result in results if result["status"] == "unsupported"),
        "operations": results,
        "errors": [result for result in results if result["status"] == "failed"],
    }


def _style_candidates(template_bundle: TemplateBundle) -> list[str]:
    if template_bundle.anchor_mapping:
        return template_bundle.anchor_mapping.style_candidates()
    return list(template_bundle.profile.styles.values())
