import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.json_utils import read_json, write_json
from StructuralAnalysis.tree_validator import assert_valid_document_tree
from .caption_engine import bind_captions
from .layout_engine import build_layout_operations
from .numbering_engine import number_document
from .render_models import RenderDocument, RenderNode, RenderOperation, RenderSection


def load_template_profile(profile_path: str) -> Dict[str, Any]:
    with open(profile_path, "r", encoding="utf-8") as f:
        return json.load(f)


def build_render_tree_from_file(
    document_tree_file: str,
    template_profile_file: str,
    output_json_file: Optional[str] = None,
) -> Dict[str, Any]:
    document_tree = read_json(document_tree_file)
    profile = load_template_profile(template_profile_file)
    render_doc = build_render_tree(document_tree, profile)
    render_dict = render_doc.to_dict()
    if output_json_file:
        write_json(output_json_file, render_dict)
    return render_dict


def build_render_tree(document_tree: Dict[str, Any], template_profile: Dict[str, Any]) -> RenderDocument:
    assert_valid_document_tree(document_tree)
    working_tree = bind_captions(document_tree)
    numbering_library = number_document(working_tree, template_profile.get("numbering", {}))

    render_doc = RenderDocument(
        metadata={
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "source_tree_version": working_tree.get("version"),
            "processing_stage": "BuildRenderTree",
        },
        template_profile={
            "name": template_profile.get("name", "enterprise_default"),
            "version": template_profile.get("version", 1),
        },
        numbering_library=numbering_library,
        caption_library=working_tree.get("caption_library", {"version": "caption-v1", "captions": []}),
        layout_constraints=deepcopy(template_profile.get("layout", {})),
        sections=[],
        audit_log=[],
    )

    for section in working_tree.get("sections", []):
        render_section = RenderSection(
            id=f"render-{section.get('id')}",
            document_section_id=section.get("id"),
            page_setup=deepcopy(section.get("page_setup", {})),
            body=[],
        )
        for child in section.get("body", {}).get("children", []):
            render_section.body.append(_render_node_from_document_node(child, template_profile, numbering_library))
        render_doc.sections.append(render_section)

    _inherit_caption_numbering(render_doc)
    _populate_node_operations(render_doc)
    render_dict = render_doc.to_dict()
    operations = build_layout_operations(render_dict, template_profile.get("layout", {}))
    render_doc.operations.extend(operations)
    return render_doc


def _render_node_from_document_node(
    node: Dict[str, Any],
    template_profile: Dict[str, Any],
    numbering_library: Dict[str, Any],
) -> RenderNode:
    node_type = node.get("type", "paragraph")
    numbering = deepcopy(numbering_library.get("nodes", {}).get(node.get("id"), {}))
    render_type = _render_type(node)
    text = node.get("text", "")
    render_node = RenderNode(
        id=f"render-{node.get('id')}",
        document_node_id=node.get("id"),
        source_refs=list(node.get("source_refs", [])),
        render_type=render_type,
        style_name=_style_for_node(node, template_profile),
        numbering=numbering,
        layout=_layout_for_node(node, template_profile),
        attrs={
            "text": text,
            "display_text": _display_text(node, numbering),
            "level": node.get("level"),
            "node_type": node_type,
            **deepcopy(node.get("attrs", {})),
        },
        children=[
            _render_node_from_document_node(child, template_profile, numbering_library)
            for child in node.get("children", [])
        ],
    )
    return render_node


def _render_type(node: Dict[str, Any]) -> str:
    node_type = node.get("type")
    if node_type == "caption":
        return node.get("attrs", {}).get("caption_type", "caption") + "_caption"
    return node_type or "paragraph"


def _style_for_node(node: Dict[str, Any], template_profile: Dict[str, Any]) -> Optional[str]:
    styles = template_profile.get("styles", {})
    node_type = node.get("type")
    if node_type == "heading":
        style_name = styles.get(f"heading_{node.get('level')}")
    elif node_type == "caption":
        caption_type = node.get("attrs", {}).get("caption_type", "figure")
        style_name = styles.get(f"{caption_type}_caption")
    else:
        style_name = styles.get(node_type)
    return style_name or node.get("style_id") or node.get("attrs", {}).get("set_style")


def _layout_for_node(node: Dict[str, Any], template_profile: Dict[str, Any]) -> Dict[str, Any]:
    layout = template_profile.get("layout", {})
    node_type = node.get("type")
    if node_type == "heading":
        return {
            "keep_with_next": layout.get("keep_heading_with_next", True),
            "page_break_before": node.get("level") == 1 and layout.get("page_break_before_heading_1", False),
        }
    if node_type in {"figure", "table"}:
        return {
            "keep_caption_with_asset": layout.get("keep_caption_with_asset", True),
        }
    return {}


def _display_text(node: Dict[str, Any], numbering: Dict[str, Any]) -> str:
    text = node.get("text", "") or ""
    display = numbering.get("display")
    if node.get("type") == "heading" and display:
        return f"{display} {text}".strip()
    if node.get("type") == "caption" and display:
        return _replace_caption_prefix(text, display)
    return text


def _replace_caption_prefix(text: str, display_number: str) -> str:
    stripped = text.strip()
    if not stripped:
        return display_number
    parts = stripped.split(maxsplit=2)
    if len(parts) >= 2 and parts[0].lower() in {"figure", "fig.", "table", "tab.", "图", "表"}:
        suffix = parts[2] if len(parts) > 2 and _looks_like_number(parts[1]) else " ".join(parts[1:])
        return f"{display_number} {suffix}".strip()
    return f"{display_number} {stripped}".strip()


def _looks_like_number(text: str) -> bool:
    return any(ch.isdigit() for ch in text)


def _inherit_caption_numbering(render_doc: RenderDocument) -> None:
    nodes = {}
    for section in render_doc.sections:
        for node in section.body:
            _index_render_nodes(node, nodes)

    for node in nodes.values():
        if not node.render_type.endswith("_caption"):
            continue
        target_id = node.attrs.get("target_node_id")
        target = nodes.get(f"render-{target_id}") or nodes.get(target_id)
        if target and target.numbering:
            node.numbering = deepcopy(target.numbering)
            node.attrs["display_text"] = _replace_caption_prefix(node.attrs.get("text", ""), target.numbering["display"])


def _index_render_nodes(node: RenderNode, nodes: Dict[str, RenderNode]) -> None:
    nodes[node.id] = node
    for child in node.children:
        _index_render_nodes(child, nodes)


def _populate_node_operations(render_doc: RenderDocument) -> None:
    for section in render_doc.sections:
        for node in section.body:
            _populate_operations_for_node(node)


def _populate_operations_for_node(node: RenderNode) -> None:
    if _is_paragraph_backed(node):
        display_text = node.attrs.get("display_text") or node.attrs.get("text", "")
        node.operations.append(
            RenderOperation(
                op="set_text",
                target_refs=list(node.source_refs),
                payload={"text": display_text},
                node_id=node.id,
            )
        )
        if node.style_name:
            node.operations.append(
                RenderOperation(
                    op="apply_paragraph_style",
                    target_refs=list(node.source_refs),
                    payload={"style_name": node.style_name},
                    node_id=node.id,
                )
            )
        if node.layout.get("keep_with_next") is not None:
            node.operations.append(
                RenderOperation(
                    op="set_keep_with_next",
                    target_refs=list(node.source_refs),
                    payload={"enabled": bool(node.layout["keep_with_next"])},
                    node_id=node.id,
                )
            )
        if node.layout.get("page_break_before") is not None:
            node.operations.append(
                RenderOperation(
                    op="set_page_break_before",
                    target_refs=list(node.source_refs),
                    payload={"enabled": bool(node.layout["page_break_before"])},
                    node_id=node.id,
                )
            )

    if node.render_type == "figure":
        node.operations.append(
            RenderOperation(
                op="center_image",
                target_refs=list(node.source_refs),
                payload={},
                node_id=node.id,
            )
        )
        node.operations.append(
            RenderOperation(
                op="resize_image_to_max_width",
                target_refs=list(node.source_refs),
                payload={"preserve_ratio": True},
                node_id=node.id,
            )
        )

    if node.render_type == "table":
        node.operations.append(
            RenderOperation(
                op="repeat_header_row",
                target_refs=list(node.source_refs),
                payload={"enabled": True},
                node_id=node.id,
            )
        )

    for child in node.children:
        _populate_operations_for_node(child)


def _is_paragraph_backed(node: RenderNode) -> bool:
    if node.render_type in {"heading", "paragraph", "figure_caption", "table_caption", "formula_caption", "formula"}:
        return any(ref.startswith("paragraph:") or ref.startswith("word-paragraph:") for ref in node.source_refs)
    return False
