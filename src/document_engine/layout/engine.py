from __future__ import annotations

from typing import Any, Dict, List

from .operations import RenderOperation


class LayoutEngine:
    def __init__(self, profile: Dict[str, Any] | None = None) -> None:
        self.profile = profile or {}

    def operations_for(self, node_id: str, node_type: str, level: int | None, source_refs: List[str]) -> List[RenderOperation]:
        operations: List[RenderOperation] = []
        if node_type == "heading":
            if level == 1 and self.profile.get("page_break_before_heading_1", False):
                operations.append(RenderOperation("set_page_break_before", source_refs, True, node_id))
            if self.profile.get("keep_heading_with_next", True):
                operations.append(RenderOperation("set_keep_with_next", source_refs, True, node_id))
        if node_type == "caption" and self.profile.get("keep_caption_with_asset", True):
            operations.append(RenderOperation("set_keep_with_next", source_refs, True, node_id))
        if node_type in {"figure", "table", "formula"} and self.profile.get("keep_caption_with_asset", True):
            operations.append(RenderOperation("set_keep_together", source_refs, True, node_id))
        if node_type == "figure" and self.profile.get("fit_images_to_page_width", True):
            operations.append(RenderOperation("center_image", source_refs, True, node_id))
            operations.append(RenderOperation("resize_image", source_refs, {"max_width_inches": self.profile.get("max_image_width_inches", 6.0)}, node_id))
        if node_type == "table":
            operations.append(RenderOperation("apply_table_style", source_refs, None, node_id))
            if self.profile.get("repeat_table_header", True):
                operations.append(RenderOperation("repeat_table_header", source_refs, True, node_id))
        return operations

