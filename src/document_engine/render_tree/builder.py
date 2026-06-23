from __future__ import annotations

from typing import Any, Dict

from document_engine.caption.engine import CaptionEngine
from document_engine.layout.engine import LayoutEngine
from document_engine.layout.operations import RenderOperation
from document_engine.numbering.engine import NumberingEngine
from document_engine.reference.engine import ReferenceEngine
from document_engine.template.profile import TemplateProfile
from document_engine.template_style.anchor_detector import semantic_id_for_style_key
from document_engine.template_style.anchor_mapping import StyleAnchorMapping
from document_engine.tree.schema import DocumentTree
from document_engine.tree.validator import assert_valid_document_tree

from .schema import RenderNode, RenderTree


def build_render_tree(
    document_tree: DocumentTree,
    template_profile: TemplateProfile,
    anchor_mapping: StyleAnchorMapping | None = None,
) -> RenderTree:
    assert_valid_document_tree(document_tree)
    numbering = NumberingEngine(template_profile.numbering).number(document_tree)
    layout_engine = LayoutEngine(template_profile.layout)
    captions = CaptionEngine().bind(document_tree)
    references = ReferenceEngine().detect(document_tree)
    render_tree = RenderTree(
        template_profile={"name": template_profile.name, "version": template_profile.version},
        numbering=numbering,
        caption_library=captions,
        references=references,
        audit_log=list(document_tree.audit_log),
    )

    for node_id in _preorder(document_tree, document_tree.root_id):
        node = document_tree.nodes[node_id]
        level = node.metadata.get("level")
        style_key = _style_key(node.node_type, level, node.metadata)
        semantic_id = semantic_id_for_style_key(style_key)
        style_name = _style_for_node(template_profile, anchor_mapping, style_key, semantic_id)
        number = numbering.get(node.node_id, {})
        display_text = _display_text(node.node_type, node.text, number)
        operations = _base_operations(node.node_id, node.node_type, node.source_refs, style_name, display_text)
        operations.extend(layout_engine.operations_for(node.node_id, node.node_type, level, node.source_refs))
        if node.node_type == "table" and operations:
            for operation in operations:
                if operation.operation == "apply_table_style" and operation.value is None:
                    operation.value = template_profile.style_for("table.normal")
        if style_key and not style_name:
            render_tree.audit_log.append(
                {"severity": "warning", "code": "template_style_missing", "node_id": node.node_id, "style_key": style_key}
            )
        render_tree.nodes[node_id] = RenderNode(
            node_id=node.node_id,
            node_type=node.node_type,
            source_refs=list(node.source_refs),
            content={"text": node.text},
            render={"style": style_name, "style_key": style_key, "semantic_id": semantic_id, "display_text": display_text, "numbering": number},
            layout={"level": level, **node.metadata},
            operations=operations,
            children=list(node.children),
        )
    return render_tree


def _preorder(tree: DocumentTree, node_id: str):
    yield node_id
    for child_id in tree.nodes[node_id].children:
        yield from _preorder(tree, child_id)


def _style_key(node_type: str, level: int | None, metadata: Dict[str, Any]) -> str | None:
    if node_type == "heading":
        return f"heading.level_{level or 1}"
    if node_type == "paragraph":
        return "paragraph.normal"
    if node_type == "caption":
        return f"caption.{metadata.get('caption_type', 'figure')}"
    if node_type == "table":
        return "table.normal"
    if node_type == "reference":
        return "reference.normal"
    if node_type == "appendix":
        return "appendix.normal"
    return None


def _style_for_node(
    template_profile: TemplateProfile,
    anchor_mapping: StyleAnchorMapping | None,
    style_key: str | None,
    semantic_id: str | None,
) -> str | None:
    if anchor_mapping and semantic_id and semantic_id in anchor_mapping.anchors:
        candidates = anchor_mapping.anchors[semantic_id].style_candidates()
        if candidates:
            return ",".join(candidates)
    return template_profile.style_for(style_key) if style_key else None


def _display_text(node_type: str, text: str, number: Dict[str, Any]) -> str:
    display = number.get("display")
    if node_type == "heading" and display:
        return f"{display} {text}".strip()
    if node_type == "caption" and display:
        return _caption_text(text, display)
    return text


def _caption_text(text: str, display: str) -> str:
    stripped = text.strip()
    if not stripped:
        return display
    if stripped.startswith(("图", "表", "Figure", "Fig.", "Table", "公式", "（", "(")):
        parts = stripped.split(maxsplit=1)
        return f"{display} {parts[1] if len(parts) > 1 else ''}".strip()
    return f"{display} {stripped}".strip()


def _base_operations(node_id: str, node_type: str, source_refs: list[str], style_name: str | None, display_text: str) -> list[RenderOperation]:
    operations: list[RenderOperation] = []
    if node_type in {"heading", "caption"}:
        operations.append(RenderOperation("set_text", source_refs, display_text, node_id))
    if style_name and node_type in {"heading", "paragraph", "caption", "reference", "appendix"}:
        operations.append(RenderOperation("apply_paragraph_style", source_refs, style_name, node_id))
    if node_type in {"heading", "caption"}:
        operations.append(RenderOperation("clear_direct_formatting", source_refs, True, node_id))
    return operations
