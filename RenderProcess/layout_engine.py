from typing import Any, Dict, List

from .render_models import RenderOperation


def build_layout_operations(render_tree: Dict[str, Any], layout_profile: Dict[str, Any] = None) -> List[RenderOperation]:
    profile = layout_profile or {}
    operations: List[RenderOperation] = []

    for section in render_tree.get("sections", []):
        for node in section.get("body", []):
            _collect_layout_operations(node, profile, operations)

    return operations


def _collect_layout_operations(node: Dict[str, Any], profile: Dict[str, Any], operations: List[RenderOperation]) -> None:
    render_type = node.get("render_type")
    source_refs = node.get("source_refs", [])

    if render_type == "heading":
        level = node.get("attrs", {}).get("level")
        if level == 1 and profile.get("page_break_before_heading_1", False):
            operations.append(
                RenderOperation(
                    op="set_page_break_before",
                    target_refs=source_refs,
                    payload={"enabled": True, "reason": "heading_1"},
                )
            )
        if profile.get("keep_heading_with_next", True):
            operations.append(
                RenderOperation(
                    op="set_keep_with_next",
                    target_refs=source_refs,
                    payload={"enabled": True, "reason": "heading"},
                )
            )

    if render_type in {"figure", "table"} and profile.get("keep_caption_with_asset", True):
        operations.append(
                RenderOperation(
                    op="set_keep_together",
                    target_refs=source_refs,
                    payload={"asset_type": render_type},
                )
        )

    if render_type == "figure" and profile.get("fit_images_to_page_width", True):
        operations.append(
                RenderOperation(
                    op="resize_image_to_max_width",
                    target_refs=source_refs,
                    payload={"preserve_ratio": True},
                )
        )

    for child in node.get("children", []):
        _collect_layout_operations(child, profile, operations)
