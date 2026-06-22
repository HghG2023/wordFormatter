from typing import Any, Dict, List


class DocumentTreeValidationError(ValueError):
    pass


def validate_document_tree(tree: Dict[str, Any]) -> List[Dict[str, Any]]:
    errors: List[Dict[str, Any]] = []

    if tree.get("version") != "document-tree-v1":
        errors.append({"code": "invalid_version", "path": "version"})

    sections = tree.get("sections")
    if not isinstance(sections, list) or not sections:
        errors.append({"code": "missing_sections", "path": "sections"})
        return errors

    seen_ids = set()
    for section_index, section in enumerate(sections):
        path = f"sections[{section_index}]"
        if not section.get("id"):
            errors.append({"code": "missing_id", "path": path})
        body = section.get("body")
        if not isinstance(body, dict):
            errors.append({"code": "missing_body", "path": f"{path}.body"})
            continue
        _validate_node(body, f"{path}.body", seen_ids, errors, require_source_refs=False)

    return errors


def assert_valid_document_tree(tree: Dict[str, Any]) -> None:
    errors = validate_document_tree(tree)
    if errors:
        raise DocumentTreeValidationError(f"Invalid DocumentTree: {errors}")


def _validate_node(
    node: Dict[str, Any],
    path: str,
    seen_ids: set,
    errors: List[Dict[str, Any]],
    require_source_refs: bool = True,
) -> None:
    node_id = node.get("id")
    if not node_id:
        errors.append({"code": "missing_id", "path": path})
    elif node_id in seen_ids:
        errors.append({"code": "duplicate_id", "path": path, "id": node_id})
    else:
        seen_ids.add(node_id)

    if not node.get("type"):
        errors.append({"code": "missing_type", "path": path})

    source_refs = node.get("source_refs", [])
    is_generated = bool(node.get("attrs", {}).get("generated"))
    if require_source_refs and node.get("type") not in {"body", "list"} and not is_generated and not source_refs:
        errors.append({"code": "missing_source_refs", "path": path, "id": node_id})
    if source_refs is not None and not isinstance(source_refs, list):
        errors.append({"code": "invalid_source_refs", "path": path, "id": node_id})

    children = node.get("children", [])
    if children is None:
        return
    if not isinstance(children, list):
        errors.append({"code": "invalid_children", "path": path, "id": node_id})
        return
    for child_index, child in enumerate(children):
        _validate_node(child, f"{path}.children[{child_index}]", seen_ids, errors)
