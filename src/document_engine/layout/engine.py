from __future__ import annotations

from typing import Any, Dict, List

from .operations import RenderOperation


class LayoutEngine:
    def __init__(self, profile: Dict[str, Any] | None = None) -> None:
        self.profile = profile or {}

    def operations_for(
        self,
        node_id: str,
        node_type: str,
        level: int | None,
        source_refs: List[Any],
        *,
        keep_with_next_for_caption_pair: bool = False,
    ) -> List[RenderOperation]:
        operations: List[RenderOperation] = []
        if node_type == "heading":
            if level == 1 and self.profile.get("page_break_before_heading_1", False):
                operations.append(RenderOperation("set_page_break_before", source_refs, True, node_id))
            if self.profile.get("keep_heading_with_next", False):
                operations.append(RenderOperation("set_keep_with_next", source_refs, True, node_id))
        if keep_with_next_for_caption_pair and self.profile.get("keep_caption_with_asset", False):
            operations.append(RenderOperation("set_keep_with_next", source_refs, True, node_id))
        if node_type in {"figure", "table", "formula"} and self.profile.get("keep_caption_with_asset", False):
            operations.append(RenderOperation("set_keep_together", source_refs, True, node_id))
        if node_type == "figure" and self.profile.get("fit_images_to_page_width", False):
            operations.append(RenderOperation("set_alignment", source_refs, "center", node_id))
            max_width = float(self.profile.get("max_image_width_inches", 0) or 0)
            if max_width > 0:
                operations.append(RenderOperation("resize_images", source_refs, {"max_width_inches": max_width}, node_id))
        if node_type == "table" and self.profile.get("repeat_table_header", False):
            operations.append(RenderOperation("repeat_table_header", source_refs, True, node_id))
        return operations

