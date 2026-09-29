from __future__ import annotations

from typing import Any, Dict

from document_engine.caption.engine import CaptionEngine
from document_engine.contracts.source_reference import source_id_of
from document_engine.layout.engine import LayoutEngine
from document_engine.layout.operations import RenderOperation
from document_engine.numbering.engine import NumberingEngine
from document_engine.reference.engine import ReferenceEngine
from document_engine.recognition.rule_evidence import explicit_heading_level
from document_engine.template.profile import TemplateProfile
from document_engine.template.capabilities import analyze_profile_capabilities
from document_engine.template.style_binding_resolver import binding_index
from document_engine.template_style.anchor_detector import semantic_id_for_style_key
from document_engine.template_style.anchor_mapping import StyleAnchorMapping
from document_engine.tree.schema import DocumentTree
from document_engine.tree.validator import assert_valid_document_tree

from .schema import RenderNode, RenderTree


def build_render_tree(
    document_tree: DocumentTree,
    template_profile: TemplateProfile,
    anchor_mapping: StyleAnchorMapping | None = None,
    *,
    style_bindings: Dict[str, Any] | None = None,
    preserve_text: bool = True,
    rewrite_numbering: bool = False,
    direct_formatting_policy: str = "safe",
    selected_capabilities: list[str] | None = None,
) -> RenderTree:
    """Compile a validated semantic tree into deterministic operations."""

    assert_valid_document_tree(document_tree)
    if direct_formatting_policy not in {"none", "safe", "aggressive"}:
        raise ValueError(f"Unsupported direct formatting policy: {direct_formatting_policy}")
    bindings = binding_index(style_bindings) if style_bindings else {}
    strict_scope = selected_capabilities is not None
    selected = set(selected_capabilities or [])
    numbering = NumberingEngine(template_profile.numbering).number(document_tree)
    layout_engine = LayoutEngine(template_profile.layout)
    render_tree = RenderTree(
        template_profile={"name": template_profile.name, "version": template_profile.version},
        style_bindings=style_bindings or {},
        config={
            "preserve_text": preserve_text,
            "rewrite_numbering": rewrite_numbering,
            "direct_formatting_policy": direct_formatting_policy,
            "capability_report": analyze_profile_capabilities(template_profile),
            "numbering_mode": "metadata_only",
            "scope_policy": "strict-selected" if strict_scope else "legacy-all",
            "selected_capabilities": sorted(selected),
        },
        numbering=numbering,
        caption_library=CaptionEngine().bind(document_tree),
        references=ReferenceEngine().detect(document_tree),
        audit_log=list(document_tree.audit_log),
    )

    caption_pair_keep_next = _caption_pair_keep_next_nodes(document_tree)
    operation_counter = 1
    for node_id in _preorder(document_tree, document_tree.root_id):
        node = document_tree.nodes[node_id]
        role = node.semantic_role or _legacy_role(node.node_type, node.metadata)
        semantic_id = role if node.semantic_role or style_bindings else (semantic_id_for_style_key(_style_key(node.node_type, node.metadata.get("level"), node.metadata)) or role)
        binding = bindings.get(role)
        style_value: Dict[str, Any] | None = None
        if binding:
            style_value = {"style_id": binding.style_id, "style_name": binding.style_name, "semantic_role": role}
        elif not style_bindings:
            style_key = _style_key(node.node_type, node.metadata.get("level"), node.metadata)
            legacy_binding = _legacy_style(template_profile, anchor_mapping, style_key)
            if legacy_binding:
                style_value = {**legacy_binding, "semantic_role": role}
        operations = _operations_for(
            node_id,
            node.node_type,
            role,
            node.source_refs,
            style_value,
            preserve_text,
            rewrite_numbering,
            node.text,
            direct_formatting_policy,
        )
        operations.extend(
            layout_engine.operations_for(
                node_id,
                node.node_type,
                node.metadata.get("level"),
                node.source_refs,
                keep_with_next_for_caption_pair=node_id in caption_pair_keep_next,
            )
        )
        if strict_scope:
            from document_engine.application.capabilities import node_capability

            capability_id = node_capability(node.node_type, role)
            if capability_id not in selected:
                operations = [RenderOperation("preserve_object", node.source_refs, True, node_id, critical=False)] if node.node_type != "document" else []
        for operation in operations:
            operation.operation_id = f"op_{operation_counter:06d}"
            operation.source_id = source_id_of(node.source_refs[0]) if node.source_refs else ""
            operation.preconditions.setdefault("expected_node_type", node.node_type)
            operation.metadata.update({"semantic_role": role})
            if strict_scope:
                operation.metadata["capability_id"] = node_capability(node.node_type, role)
            operation_counter += 1
        number = numbering.get(node.node_id, {})
        display_text = node.text  # Numbering rewrite is deliberately disabled.
        render_tree.nodes[node_id] = RenderNode(
            node_id=node.node_id,
            node_type=node.node_type,
            semantic_role=role,
            source_refs=list(node.source_refs),
            content={"text": node.text, "preserve_text": preserve_text},
            render={
                "style": style_value.get("style_name") if style_value else None,
                "style_binding": style_value,
                "style_key": role,
                "semantic_id": semantic_id,
                "display_text": display_text,
                "numbering": number,
            },
            layout={"level": node.metadata.get("level"), **node.metadata},
            operations=operations,
            children=list(node.children),
        )
    return render_tree


def _preorder(tree: DocumentTree, node_id: str):
    yield node_id
    for child_id in tree.nodes[node_id].children:
        yield from _preorder(tree, child_id)


def _caption_pair_keep_next_nodes(tree: DocumentTree) -> set[str]:
    """Return the first node in each adjacent asset/caption semantic pair."""

    ordered_ids = list(_preorder(tree, tree.root_id))
    positions = {node_id: index for index, node_id in enumerate(ordered_ids)}
    keep_next: set[str] = set()
    for caption in tree.nodes.values():
        if caption.node_type != "caption":
            continue
        target_id = str(caption.metadata.get("target_node_id") or "")
        target = tree.nodes.get(target_id)
        if target is None:
            continue
        if positions.get(caption.node_id, -1) < positions.get(target_id, -1):
            keep_next.add(caption.node_id)
        elif target.node_type in {"figure", "formula"}:
            keep_next.add(target_id)
    return keep_next


def _operations_for(
    node_id: str,
    node_type: str,
    role: str,
    source_refs: list[Any],
    style_value: Dict[str, Any] | None,
    preserve_text: bool,
    rewrite_numbering: bool,
    source_text: str,
    direct_formatting_policy: str,
) -> list[RenderOperation]:
    operations: list[RenderOperation] = []
    if node_type == "document":
        return operations
    if role in {"table.normal", "table"}:
        if style_value:
            operations.append(RenderOperation("apply_table_style", source_refs, style_value, node_id))
        operations.append(RenderOperation("preserve_object", source_refs, True, node_id))
        return operations
    if role in {"figure", "figure.container", "unknown", "passthrough"} or node_type in {"figure", "unknown", "passthrough"}:
        if style_value and role == "figure.container":
            operations.append(RenderOperation("apply_paragraph_style", source_refs, style_value, node_id))
        operations.append(RenderOperation("preserve_object", source_refs, True, node_id))
    elif style_value:
        operations.append(RenderOperation("apply_paragraph_style", source_refs, style_value, node_id))
    else:
        operations.append(RenderOperation("preserve_object", source_refs, True, node_id, critical=False))
    if not preserve_text:
        operations.append(RenderOperation("set_text", source_refs, "", node_id, metadata={"allow_text_rewrite": True}))
    if node_type == "heading" and preserve_text and not rewrite_numbering and explicit_heading_level(source_text) is not None:
        operations.append(
            RenderOperation(
                "suppress_style_numbering",
                source_refs,
                True,
                node_id,
                metadata={"reason": "source_heading_text_already_contains_numbering"},
            )
        )
    if direct_formatting_policy != "none" and node_type in {"document_title", "heading", "paragraph", "caption", "figure"}:
        operations.append(RenderOperation("clear_direct_formatting", source_refs, direct_formatting_policy, node_id, critical=False))
    return operations


def _legacy_role(node_type: str, metadata: Dict[str, Any]) -> str:
    if node_type == "heading":
        return f"heading.level_{metadata.get('level', 1)}"
    if node_type == "paragraph":
        return "paragraph.normal"
    if node_type == "caption":
        return f"caption.{metadata.get('caption_type', 'figure')}"
    if node_type == "table":
        return "table.normal"
    if node_type == "figure":
        return "figure.container"
    return node_type


def _style_key(node_type: str, level: int | None, metadata: Dict[str, Any]) -> str | None:
    if node_type == "heading":
        return f"heading.level_{level or 1}"
    if node_type == "paragraph":
        return "paragraph.normal"
    if node_type == "caption":
        return f"caption.{metadata.get('caption_type', 'figure')}"
    if node_type == "table":
        return "table.normal"
    return None


def _legacy_style(profile: TemplateProfile, mapping: StyleAnchorMapping | None, style_key: str | None) -> Dict[str, str] | None:
    semantic_id = semantic_id_for_style_key(style_key)
    if mapping and semantic_id and semantic_id in mapping.anchors:
        anchor = mapping.anchors[semantic_id]
        style_id = anchor.style_id or anchor.style_name
        style_name = anchor.style_name or anchor.style_id
        return {"style_id": style_id, "style_name": style_name} if style_id and style_name else None
    value = profile.style_for(style_key) if style_key else None
    return {"style_id": value, "style_name": value} if value else None
