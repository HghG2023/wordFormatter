from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.json_utils import load_styles, read_json, write_json
from .tree_models import DocumentNode, DocumentTree, SectionNode


HEADING_PREFIX = "heading_"
CAPTION_TYPES = {"figure", "image", "table"}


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
    metadata = _build_metadata(recognize_data, source_path)
    tree = DocumentTree(
        metadata=metadata,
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

    for paragraph in recognize_data.get("paragraphs", []):
        text = (paragraph.get("clean_text") or paragraph.get("text") or "").strip()
        if not text and not paragraph.get("has_image") and not paragraph.get("has_math"):
            continue

        semantic_type = _semantic_type(paragraph)
        if semantic_type.startswith(HEADING_PREFIX):
            level = _heading_level(semantic_type)
            node = _node_from_paragraph("heading", paragraph, text, level=level)
            _append_heading(body, heading_stack, node, tree.audit_log)
            continue

        parent = heading_stack[-1][1] if heading_stack else body
        emitted_media = False

        if paragraph.get("has_image"):
            image_ref, image_cursor = _next_asset_ref(tree.asset_library.get("images", []), image_cursor)
            image_node = _node_from_paragraph(
                "figure",
                paragraph,
                text if text == "/" else "",
                attrs={"asset_ref": image_ref} if image_ref else {},
            )
            if image_ref:
                image_node.source_refs.append(image_ref)
            parent.children.append(image_node)
            emitted_media = True

        if paragraph.get("has_math"):
            formula_refs = _formula_refs_for_paragraph(
                tree.asset_library.get("formulas", []),
                paragraph.get("index"),
            )
            formula_node = _node_from_paragraph("formula", paragraph, text, attrs={"formula_refs": formula_refs})
            formula_node.source_refs.extend(formula_refs)
            parent.children.append(formula_node)
            continue

        if semantic_type in CAPTION_TYPES:
            caption_node = _node_from_paragraph(
                "caption",
                paragraph,
                text,
                attrs={"caption_type": "figure" if semantic_type in {"figure", "image"} else "table"},
            )
            parent.children.append(caption_node)
            if semantic_type == "table":
                table_ref, table_cursor = _next_asset_ref(tree.asset_library.get("tables", []), table_cursor)
                if table_ref:
                    table_node = DocumentNode(
                        id=f"table-{table_cursor}",
                        type="table",
                        source_refs=[table_ref],
                        attrs={"asset_ref": table_ref, "caption_ref": caption_node.id},
                    )
                    parent.children.append(table_node)
            continue

        if text and not (emitted_media and text == "/"):
            parent.children.append(_node_from_paragraph("paragraph", paragraph, text))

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
        return rule_type
    set_style = paragraph.get("set_style", "")
    if "GS1" in set_style or "Heading 1" in set_style:
        return "heading_1"
    if "GS2" in set_style or "Heading 2" in set_style:
        return "heading_2"
    if "GS3" in set_style or "Heading 3" in set_style:
        return "heading_3"
    if "GS4" in set_style or "Heading 4" in set_style:
        return "heading_4"
    if "表" in set_style or "table" in set_style.lower():
        return "table"
    if "图" in set_style or "figure" in set_style.lower() or "image" in set_style.lower():
        return "figure"
    return "paragraph"


def _heading_level(semantic_type: str) -> int:
    try:
        return int(semantic_type.replace(HEADING_PREFIX, ""))
    except ValueError:
        return 1


def _append_heading(
    body: DocumentNode,
    heading_stack: List[Tuple[int, DocumentNode]],
    node: DocumentNode,
    audit_log: List[Dict[str, Any]],
) -> None:
    level = node.level or 1
    if heading_stack and level > heading_stack[-1][0] + 1:
        audit_log.append(
            {
                "level": "warning",
                "code": "heading_level_jump",
                "message": "Heading level jumped; original level was preserved.",
                "node_id": node.id,
                "from_level": heading_stack[-1][0],
                "to_level": level,
            }
        )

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
