from copy import deepcopy
from typing import Any, Dict, List, Optional


def bind_captions(document_tree: Dict[str, Any]) -> Dict[str, Any]:
    tree = deepcopy(document_tree)
    caption_entries: List[Dict[str, Any]] = []

    for section in tree.get("sections", []):
        body = section.get("body", {})
        _bind_in_children(body.get("children", []), caption_entries)

    tree.setdefault("metadata", {})["caption_bindings"] = len(caption_entries)
    tree["caption_library"] = {"version": "caption-v1", "captions": caption_entries}
    return tree


def _bind_in_children(nodes: List[Dict[str, Any]], caption_entries: List[Dict[str, Any]]) -> None:
    last_asset: Dict[str, Optional[str]] = {"figure": None, "table": None, "formula": None}
    pending_caption: Dict[str, Optional[str]] = {"figure": None, "table": None, "formula": None}

    for node in nodes:
        node_type = node.get("type")
        if node_type in last_asset:
            last_asset[node_type] = node.get("id")
            if pending_caption.get(node_type):
                _link_caption(node, pending_caption[node_type], caption_entries)
                pending_caption[node_type] = None

        if node_type == "caption":
            caption_type = node.get("attrs", {}).get("caption_type", "figure")
            target_id = last_asset.get(caption_type)
            if target_id:
                node.setdefault("attrs", {})["target_node_id"] = target_id
                caption_entries.append(
                    {"caption_node_id": node.get("id"), "target_node_id": target_id, "caption_type": caption_type}
                )
            else:
                pending_caption[caption_type] = node.get("id")

        _bind_in_children(node.get("children", []), caption_entries)


def _link_caption(node: Dict[str, Any], caption_id: Optional[str], caption_entries: List[Dict[str, Any]]) -> None:
    if not caption_id:
        return
    node.setdefault("attrs", {})["caption_node_id"] = caption_id
    caption_entries.append(
        {"caption_node_id": caption_id, "target_node_id": node.get("id"), "caption_type": node.get("type")}
    )
