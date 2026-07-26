from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from document_engine.render_tree.schema import RenderTree
from document_engine.template.profile import TemplateBundle

from .docx_inplace_renderer import DocxInPlaceRenderer
from .docx_rebuild_renderer import DocxRebuildRenderer


def render_word(
    render_tree: RenderTree,
    output_docx: str | Path,
    mode: str = "inplace",
    input_docx: str | Path | None = None,
    template_bundle: TemplateBundle | None = None,
) -> Dict[str, Any]:
    if mode == "inplace" and input_docx:
        return DocxInPlaceRenderer().render(render_tree, input_docx, output_docx, template_bundle=template_bundle)
    return DocxRebuildRenderer().render(render_tree, output_docx, template_bundle=template_bundle)
