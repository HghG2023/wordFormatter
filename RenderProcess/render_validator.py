from typing import Any, Dict, List


class RenderTreeValidationError(ValueError):
    pass


def validate_render_tree(render_tree: Dict[str, Any]) -> List[Dict[str, Any]]:
    errors: List[Dict[str, Any]] = []

    if render_tree.get("version") != "render-tree-v1":
        errors.append({"code": "invalid_version", "path": "version"})

    sections = render_tree.get("sections")
    if not isinstance(sections, list) or not sections:
        errors.append({"code": "missing_sections", "path": "sections"})
        return errors

    seen_ids = set()
    for section_index, section in enumerate(sections):
        if not section.get("id"):
            errors.append({"code": "missing_id", "path": f"sections[{section_index}]"})
        body = section.get("body", [])
        if not isinstance(body, list):
            errors.append({"code": "invalid_body", "path": f"sections[{section_index}].body"})
            continue
        for node_index, node in enumerate(body):
            _validate_render_node(node, f"sections[{section_index}].body[{node_index}]", seen_ids, errors)

    return errors


def assert_valid_render_tree(render_tree: Dict[str, Any]) -> None:
    errors = validate_render_tree(render_tree)
    if errors:
        raise RenderTreeValidationError(f"Invalid RenderTree: {errors}")


def _validate_render_node(
    node: Dict[str, Any],
    path: str,
    seen_ids: set,
    errors: List[Dict[str, Any]],
) -> None:
    node_id = node.get("id")
    if not node_id:
        errors.append({"code": "missing_id", "path": path})
    elif node_id in seen_ids:
        errors.append({"code": "duplicate_id", "path": path, "id": node_id})
    else:
        seen_ids.add(node_id)

    if not node.get("document_node_id"):
        errors.append({"code": "missing_document_node_id", "path": path, "id": node_id})
    if not node.get("render_type"):
        errors.append({"code": "missing_render_type", "path": path, "id": node_id})
    if not isinstance(node.get("source_refs", []), list):
        errors.append({"code": "invalid_source_refs", "path": path, "id": node_id})

    for child_index, child in enumerate(node.get("children", [])):
        _validate_render_node(child, f"{path}.children[{child_index}]", seen_ids, errors)
