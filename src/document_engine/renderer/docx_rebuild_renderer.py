from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from docx import Document

from document_engine.render_tree.schema import RenderTree
from document_engine.template.profile import TemplateBundle
from .style_copy import copy_template_styles_into_docx


class DocxRebuildRenderer:
    def render(self, render_tree: RenderTree, output_docx: str | Path, template_bundle: TemplateBundle | None = None) -> Dict[str, Any]:
        target = Path(output_docx)
        target.parent.mkdir(parents=True, exist_ok=True)
        document = Document()
        results = []
        for node_id in _preorder(render_tree, render_tree.root_id):
            if node_id == render_tree.root_id:
                continue
            node = render_tree.nodes[node_id]
            display_text = node.render.get("display_text") or node.content.get("text", "")
            try:
                if node.node_type == "table":
                    table = document.add_table(rows=1, cols=1)
                    table.cell(0, 0).text = "[table placeholder]"
                    if node.render.get("style"):
                        table.style = node.render["style"]
                elif node.node_type in {"figure", "formula"}:
                    document.add_paragraph(f"[{node.node_type} placeholder]")
                elif display_text:
                    paragraph = document.add_paragraph(display_text)
                    if node.render.get("style"):
                        paragraph.style = node.render["style"]
                results.append({"operation": "rebuild_node", "node_id": node_id, "source_refs": node.source_refs, "status": "success", "message": ""})
            except Exception as exc:
                results.append({"operation": "rebuild_node", "node_id": node_id, "source_refs": node.source_refs, "status": "failed", "message": str(exc)})
        document.save(str(target))
        style_copy_report = {"status": "skipped", "message": "JSON-only template or no template bundle.", "copied_styles": [], "failed_styles": []}
        if template_bundle and template_bundle.template_docx:
            names = template_bundle.anchor_mapping.style_candidates() if template_bundle.anchor_mapping else template_bundle.profile.styles.values()
            style_copy_report = copy_template_styles_into_docx(target, template_bundle.template_docx, names)
        return {
            "version": "render-report-v1",
            "mode": "rebuild",
            "output_docx": str(target),
            "style_copy": style_copy_report,
            "success_operations": sum(1 for result in results if result["status"] == "success"),
            "failed_operations": sum(1 for result in results if result["status"] == "failed"),
            "skipped_operations": 0,
            "unsupported_operations": 0,
            "operations": results,
            "errors": [result for result in results if result["status"] == "failed"],
        }


def _preorder(render_tree: RenderTree, node_id: str):
    yield node_id
    for child_id in render_tree.nodes[node_id].children:
        yield from _preorder(render_tree, child_id)
