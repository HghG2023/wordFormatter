from pathlib import Path
from typing import Any, Dict, List


def legacy_mapping_from_render_tree(render_tree: Dict[str, Any]) -> List[Dict[str, Any]]:
    mapping: List[Dict[str, Any]] = []
    for section in render_tree.get("sections", []):
        for node in section.get("body", []):
            _collect_legacy_mapping(node, mapping)
    mapping.sort(key=lambda item: item.get("index", 10**12))
    return mapping


def render_to_docx(render_tree: Dict[str, Any], input_docx: str, output_docx: str) -> Path:
    raise NotImplementedError(
        "Use RenderProcess.renderer.render_to_docx(render_json_path, input_docx, output_docx)."
    )


def _collect_legacy_mapping(node: Dict[str, Any], mapping: List[Dict[str, Any]]) -> None:
    paragraph_index = _paragraph_index(node.get("source_refs", []))
    if paragraph_index is not None and node.get("style_name"):
        mapping.append(
            {
                "index": paragraph_index,
                "global_para_id": _word_paragraph_id(node.get("source_refs", [])),
                "text": node.get("attrs", {}).get("text", ""),
                "clean_text": node.get("attrs", {}).get("text", ""),
                "set_style": node.get("style_name"),
                "rewrite_text": node.get("render_type") in {"heading", "figure_caption", "table_caption", "formula_caption"},
                "render_node_id": node.get("id"),
                "document_node_id": node.get("document_node_id"),
                "numbering": node.get("numbering", {}),
            }
        )
    for child in node.get("children", []):
        _collect_legacy_mapping(child, mapping)


def _paragraph_index(source_refs: List[str]) -> Any:
    for ref in source_refs:
        if ref.startswith("paragraph:"):
            try:
                return int(ref.split(":", 1)[1])
            except ValueError:
                return ref.split(":", 1)[1]
    return None


def _word_paragraph_id(source_refs: List[str]) -> Any:
    for ref in source_refs:
        if ref.startswith("word-paragraph:"):
            try:
                return int(ref.split(":", 1)[1])
            except ValueError:
                return ref.split(":", 1)[1]
    return None
