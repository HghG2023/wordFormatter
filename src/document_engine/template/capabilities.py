from __future__ import annotations

from typing import Any, Dict

from .profile import TemplateProfile


def analyze_profile_capabilities(profile: TemplateProfile) -> Dict[str, Any]:
    """Describe which requested profile features have a real execution path."""

    layout = profile.layout
    toc_requested = bool(layout.get("insert_toc", False) or profile.toc.get("enabled", False))
    header_footer_requested = bool(profile.header_footer.get("enabled", False))
    features = [
        _feature("layout.page_break_before_heading_1", bool(layout.get("page_break_before_heading_1", False)), "supported", "set_page_break_before"),
        _feature("layout.keep_heading_with_next", bool(layout.get("keep_heading_with_next", False)), "supported", "set_keep_with_next"),
        _feature("layout.keep_caption_with_asset", bool(layout.get("keep_caption_with_asset", False)), "supported", "set_keep_with_next/set_keep_together"),
        _feature("layout.max_image_width_inches", bool(layout.get("fit_images_to_page_width", False)), "supported", "resize_images"),
        _feature("layout.repeat_table_header", bool(layout.get("repeat_table_header", False)), "supported", "repeat_table_header"),
        _feature("toc", toc_requested, "unsupported", None),
        _feature("header_footer", header_footer_requested, "unsupported", None),
        {
            "feature": "numbering",
            "requested": bool(profile.numbering),
            "status": "metadata_only" if profile.numbering else "not_requested",
            "operation": None,
            "message": "Numbering is calculated for audit only; source text and Word fields are not rewritten.",
        },
    ]
    unsupported = [item["feature"] for item in features if item["requested"] and item["status"] == "unsupported"]
    metadata_only = [item["feature"] for item in features if item["requested"] and item["status"] == "metadata_only"]
    return {
        "schema_version": "profile-capability-report-v1",
        "features": features,
        "unsupported_requested_features": unsupported,
        "metadata_only_features": metadata_only,
        "fully_executable": not unsupported and not metadata_only,
    }


def _feature(feature: str, requested: bool, supported_status: str, operation: str | None) -> Dict[str, Any]:
    return {
        "feature": feature,
        "requested": requested,
        "status": supported_status if requested else "not_requested",
        "operation": operation if requested else None,
    }
