from .style_applier import StyleApplier
from .style_resolver import (
    first_style_candidate,
    normalize_semantic_type,
    semantic_from_style,
    split_style_candidates,
    style_candidates_for_semantic,
)

__all__ = [
    "StyleApplier",
    "first_style_candidate",
    "normalize_semantic_type",
    "semantic_from_style",
    "split_style_candidates",
    "style_candidates_for_semantic",
]
from .post_processor import DocumentPostProcessor
