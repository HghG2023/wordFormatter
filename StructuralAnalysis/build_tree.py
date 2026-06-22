from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from core.json_utils import load_styles, read_json, write_json
from FormatProcess.style_resolver import normalize_semantic_type, semantic_from_style
from .tree_models import DocumentNode, DocumentTree, SectionNode


HEADING_PREFIX = "heading_"
CAPTION_TYPES = {"figure", "image", "table", "formula"}


def build_document_tree_from_file(
    recognize_json_file: str,
    output_json_file: Optional[str] = None,
) -> Dict[str, Any]:
    data = read_json(recognize_json_file)
    tree = build_document_tree(data, source_path=recognize_json_file)
    tree_dict = tree.to_dict()
    if output_json_file:
        write_json(output_json_file, tree_dict)
    return tree_dict


def build_document_tree(recognize_data: Dict[str, Any], source_path: Optional[str] = None) -> DocumentTree:
    tree = DocumentTree(
        metadata=_build_metadata(recognize_data, source_path),
        style_library=_build_style_library(),
        numbering_library={},
        asset_library=_build_asset_library(recognize_data),
        sections=[SectionNode(id="sec-1")],
        layout_constraints={},
    )

    body = tree.sections[0].body
    heading_stack: List[Tuple[int, DocumentNode]] = []
    image_cursor = 0
    table_cursor = 0
    consumed_assets: Dict[str, Set[str]] = {"images": set(), "tables": set(), "formulas": set()}
    list_state: Dict[str, Optional[DocumentNode]] = {"node": None, "parent": None}

    for paragraph in recognize_data.get("paragraphs", []):
        text = (paragraph.get("clean_text") or paragraph.get("text") or "").strip()
        if not text and not paragraph.get("has_image") and not paragraph.get("has_math"):
            continue

        semantic_type = _semantic_type(paragraph)
        if semantic_type.startswith(HEADING_PREFIX):
            node = _node_from_paragraph("heading", paragraph, text, level=_heading_level(semantic_type))
            _append_heading(body, heading_stack, node, tree.audit_log)
            _reset_list_state(list_state)
            continue

        parent = heading_stack[-1][1] if heading_stack else body
        emitted_media = False

        if paragraph.get("has_image"):
            image_ref, image_cursor = _next_asset_ref(tree.asset_library.get("images", []), image_cursor)
            if image_ref:
                consumed_assets["images"].add(image_ref)
            image_node = _node_from_paragraph(
                "figure",
                paragraph,
                "" if text == "/" else text,
                attrs={"asset_ref": image_ref} if image_ref else {},
            )
            if image_ref:
                image_node.source_refs.append(image_ref)
            parent.children.append(image_node)
            _reset_list_state(list_state)
            emitted_media = True

        if paragraph.get("has_math"):
            formula_refs = _formula_refs_for_paragraph(
                tree.asset_library.get("formulas", []),
                paragraph.get("index"),
            )
            consumed_assets["formulas"].update(formula_refs)
            formula_node = _node_from_paragraph("formula", paragraph, text, attrs={"formula_refs": formula_refs})
            formula_node.source_refs.extend(formula_refs)
            parent.children.append(formula_node)
            _reset_list_state(list_state)
            continue

        if semantic_type in CAPTION_TYPES:
            caption_type = "figure" if semantic_type in {"figure", "image"} else semantic_type
            caption_node = _node_from_paragraph(
                "caption",
                paragraph,
                text,
                attrs={"caption_type": caption_type},
            )
            parent.children.append(caption_node)

            if caption_type == "table":
                table_ref, table_cursor = _next_asset_ref(tree.asset_library.get("tables", []), table_cursor)
                if table_ref:
                    consumed_assets["tables"].add(table_ref)
                    parent.children.append(
                        DocumentNode(
                            id=f"table-{table_cursor}",
                            type="table",
                            source_refs=[table_ref],
                            attrs={"asset_ref": table_ref, "caption_ref": caption_node.id},
                        )
                    )
            _reset_list_state(list_state)
            continue

        if text and not (emitted_media and text == "/"):
            if _is_list_item(paragraph):
                list_node = _ensure_list_node(parent, paragraph, list_state)
                list_node.children.append(_node_from_paragraph("list_item", paragraph, text))
            else:
                _reset_list_state(list_state)
                parent.children.append(_node_from_paragraph("paragraph", paragraph, text))

    _append_unconsumed_assets(body, tree.asset_library, consumed_assets, tree.audit_log)
    return tree


def _build_metadata(data: Dict[str, Any], source_path: Optional[str]) -> Dict[str, Any]:
    raw_metadata = dict(data.get("metadata", {}))
    raw_metadata.update(
        {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "source_path": str(Path(source_path).resolve()) if source_path else None,
            "tree_version": "document-tree-v1",
            "processing_stage": "BuildTree",
            "total_formulas": len(data.get("formulas", [])),
            "total_tables": len(data.get("tables", [])),
            "total_images": len(data.get("images", [])),
        }
    )
    return raw_metadata


def _build_style_library() -> Dict[str, Any]:
    try:
        styles = load_styles()
    except FileNotFoundError:
        return {}
    return {
        key: {
            "style_id": key,
            "style_name": value[0] if len(value) > 0 else None,
            "description": value[1] if len(value) > 1 else None,
            "semantic_type": value[2] if len(value) > 2 else None,
        }
        for key, value in styles.items()
    }


def _build_asset_library(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "tables": [
            {
                **table,
                "ref": f"table:{table.get('index', idx)}",
            }
            for idx, table in enumerate(data.get("tables", []))
        ],
        "images": [
            {
                **image,
                "ref": f"image:{image.get('image_id') or image.get('shape_id', idx)}",
            }
            for idx, image in enumerate(data.get("images", []))
        ],
        "formulas": [
            {
                **formula,
                "ref": f"formula:{formula.get('para_index', idx)}",
            }
            for idx, formula in enumerate(data.get("formulas", []))
        ],
    }


def _semantic_type(paragraph: Dict[str, Any]) -> str:
    rule_type = paragraph.get("rule_matched_style")
    if rule_type:
        semantic = normalize_semantic_type(rule_type)
        if semantic:
            return semantic
    return semantic_from_style(paragraph.get("set_style", ""), fallback="paragraph")


def _heading_level(semantic_type: str) -> int:
    try:
        return max(1, min(6, int(semantic_type.replace(HEADING_PREFIX, ""))))
    except ValueError:
        return 1


def _append_heading(
    body: DocumentNode,
    heading_stack: List[Tuple[int, DocumentNode]],
    node: DocumentNode,
    audit_log: List[Dict[str, Any]],
) -> None:
    original_level = node.level or 1
    level = original_level
    if not heading_stack and level > 1:
        level = 1
        node.level = level
        node.attrs["original_level"] = original_level
        audit_log.append(_heading_repair_audit(node.id, original_level, level, "Heading started below level 1."))

    if heading_stack and level > heading_stack[-1][0] + 1:
        repaired_level = heading_stack[-1][0] + 1
        node.level = repaired_level
        node.attrs["original_level"] = original_level
        audit_log.append(
            _heading_repair_audit(node.id, original_level, repaired_level, "Heading level jumped and was repaired.")
        )
        level = repaired_level

    while heading_stack and heading_stack[-1][0] >= level:
        heading_stack.pop()

    parent = heading_stack[-1][1] if heading_stack else body
    parent.children.append(node)
    heading_stack.append((level, node))


def _node_from_paragraph(
    node_type: str,
    paragraph: Dict[str, Any],
    text: str,
    level: Optional[int] = None,
    attrs: Optional[Dict[str, Any]] = None,
) -> DocumentNode:
    index = paragraph.get("index")
    source_refs = []
    if index is not None:
        source_refs.append(f"paragraph:{index}")
    global_para_id = paragraph.get("global_para_id")
    if global_para_id is not None:
        source_refs.append(f"word-paragraph:{global_para_id}")

    node_attrs = {
        "style_name": paragraph.get("style_name"),
        "set_style": paragraph.get("set_style"),
        "rule_matched_style": paragraph.get("rule_matched_style"),
        "list_string": paragraph.get("list_string"),
        "semantic_type": _semantic_type(paragraph),
    }
    if attrs:
        node_attrs.update(attrs)

    return DocumentNode(
        id=f"{node_type}-{index if index is not None else 'unknown'}",
        type=node_type,
        source_refs=source_refs,
        text=text,
        level=level,
        style_id=paragraph.get("set_style"),
        confidence=paragraph.get("confidence"),
        attrs={k: v for k, v in node_attrs.items() if v is not None},
    )


def _next_asset_ref(assets: List[Dict[str, Any]], cursor: int) -> Tuple[Optional[str], int]:
    if cursor >= len(assets):
        return None, cursor
    ref = assets[cursor].get("ref")
    return ref, cursor + 1


def _formula_refs_for_paragraph(formulas: List[Dict[str, Any]], para_index: Any) -> List[str]:
    refs = []
    for formula in formulas:
        if formula.get("para_index") == para_index and formula.get("ref"):
            refs.append(formula["ref"])
    return refs


def _is_list_item(paragraph: Dict[str, Any]) -> bool:
    return bool(str(paragraph.get("list_string") or "").strip())


def _ensure_list_node(
    parent: DocumentNode,
    paragraph: Dict[str, Any],
    list_state: Dict[str, Optional[DocumentNode]],
) -> DocumentNode:
    current = list_state.get("node")
    if current is not None and list_state.get("parent") is parent:
        return current

    index = paragraph.get("index", len(parent.children))
    list_node = DocumentNode(
        id=f"list-{index}",
        type="list",
        source_refs=[],
        attrs={
            "list_type": "ordered" if any(ch.isdigit() for ch in str(paragraph.get("list_string") or "")) else "bullet",
            "generated": True,
        },
    )
    parent.children.append(list_node)
    list_state["node"] = list_node
    list_state["parent"] = parent
    return list_node


def _reset_list_state(list_state: Dict[str, Optional[DocumentNode]]) -> None:
    list_state["node"] = None
    list_state["parent"] = None


def _append_unconsumed_assets(
    body: DocumentNode,
    asset_library: Dict[str, Any],
    consumed_assets: Dict[str, Set[str]],
    audit_log: List[Dict[str, Any]],
) -> None:
    for table in asset_library.get("tables", []):
        ref = table.get("ref")
        if ref and ref not in consumed_assets["tables"]:
            node = DocumentNode(
                id=f"table-orphan-{table.get('index', len(body.children))}",
                type="table",
                source_refs=[ref],
                attrs={"asset_ref": ref, "generated": True},
            )
            body.children.append(node)
            audit_log.append(_orphan_asset_audit(node.id, ref, "table"))

    for image in asset_library.get("images", []):
        ref = image.get("ref")
        if ref and ref not in consumed_assets["images"]:
            node = DocumentNode(
                id=f"figure-orphan-{image.get('image_id') or image.get('shape_id', len(body.children))}",
                type="figure",
                source_refs=[ref],
                attrs={"asset_ref": ref, "generated": True},
            )
            body.children.append(node)
            audit_log.append(_orphan_asset_audit(node.id, ref, "figure"))


def _heading_repair_audit(node_id: str, from_level: int, to_level: int, message: str) -> Dict[str, Any]:
    return {
        "level": "warning",
        "code": "heading_level_repaired",
        "message": message,
        "node_id": node_id,
        "from_level": from_level,
        "to_level": to_level,
    }


def _orphan_asset_audit(node_id: str, ref: str, asset_type: str) -> Dict[str, Any]:
    return {
        "level": "warning",
        "code": "orphan_asset_attached",
        "message": f"Unreferenced {asset_type} asset was attached to the document body.",
        "node_id": node_id,
        "source_ref": ref,
    }
