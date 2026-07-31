from __future__ import annotations

from typing import Any, Dict

from document_engine.renderer.source_locator import SourceLocator

from .base import execute_safely


class MetadataOperationHandler:
    capabilities = frozenset({"metadata.core_properties"})
    composable = True

    _ALLOWED = {"title", "subject", "author", "keywords", "comments", "category", "identifier", "language", "version", "last_modified_by"}

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            if not isinstance(locator_or_indexes, SourceLocator):
                raise ValueError("Metadata operations require SourceLocator")
            values = dict(operation.get("value") or {})
            unknown = sorted(set(values) - self._ALLOWED)
            if unknown:
                raise ValueError(f"Unsupported or sensitive core metadata fields: {unknown}")
            properties = locator_or_indexes.document.core_properties
            changed = []
            for key, value in sorted(values.items()):
                current = getattr(properties, key)
                if current != value:
                    setattr(properties, key, str(value))
                    changed.append(key)
            return {"status": "written" if changed else "reused", "changed_fields": changed}, {"metadata_changed": bool(changed)}, [{"kind": "metadata", "changed_fields": changed}]

        return execute_safely(operation, run)
