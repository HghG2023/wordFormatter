from __future__ import annotations

from typing import Any, Dict

from document_engine.renderer.operation_executor import _resize_images
from document_engine.renderer.source_locator import SourceLocator

from .base import execute_safely, first_source_ref


class ImageOperationHandler:
    capabilities = frozenset({"image.resize", "image.dpi.audit"})
    composable = True

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            if not isinstance(locator_or_indexes, SourceLocator):
                raise ValueError("Image operations require SourceLocator")
            target = locator_or_indexes.resolve(first_source_ref(operation), expected_kind="figure_container", verify_fingerprint=False)
            value = dict(operation.get("value") or {})
            if not value.get("preserve_aspect_ratio", True):
                raise ValueError("Image fit may not disable aspect-ratio preservation")
            actual = _resize_images(target, value)
            return actual, {"media_changed": False, "relationship_changed": False, "layout_changed": actual["extent_elements_resized"] > 0}, [{"kind": "image", **actual}]

        return execute_safely(operation, run)
