from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List, Optional


CAPTION_TYPES = {"figure", "table", "formula"}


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
    last_asset: Dict[str, Optional[Dict[str, Any]]] = {kind: None for kind in CAPTION_TYPES}
    pending_caption: Dict[str, Optional[Dict[str, Any]]] = {kind: None for kind in CAPTION_TYPES}

    for node in nodes:
        node_type = node.get("type")
        if node_type in CAPTION_TYPES:
            last_asset[node_type] = node
            pending = pending_caption.get(node_type)
            if pending:
                _link_caption_and_asset(pending, node, node_type, caption_entries)
                pending_caption[node_type] = None

        if node_type == "caption":
            caption_type = node.get("attrs", {}).get("caption_type", "figure")
            if caption_type not in CAPTION_TYPES:
                caption_type = "figure"
                node.setdefault("attrs", {})["caption_type"] = caption_type

            target = last_asset.get(caption_type)
            if target:
                _link_caption_and_asset(node, target, caption_type, caption_entries)
            else:
                pending_caption[caption_type] = node

        _bind_in_children(node.get("children", []), caption_entries)


def _link_caption_and_asset(
    caption_node: Dict[str, Any],
    asset_node: Dict[str, Any],
    caption_type: str,
    caption_entries: List[Dict[str, Any]],
) -> None:
    caption_id = caption_node.get("id")
    target_id = asset_node.get("id")
    if not caption_id or not target_id:
        return

    caption_node.setdefault("attrs", {})["target_node_id"] = target_id
    asset_node.setdefault("attrs", {})["caption_node_id"] = caption_id
    asset_node.setdefault("attrs", {})["caption_ref"] = caption_id

    entry = {
        "caption_node_id": caption_id,
        "target_node_id": target_id,
        "caption_type": caption_type,
    }
    if entry not in caption_entries:
        caption_entries.append(entry)
