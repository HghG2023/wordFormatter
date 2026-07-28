from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Protocol

from document_engine.utils.errors import DocumentEngineError


class OperationHandler(Protocol):
    capabilities: frozenset[str]
    composable: bool

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        ...


@dataclass(frozen=True)
class HandlerRegistration:
    handler: OperationHandler
    capabilities: frozenset[str]
    composable: bool = False


class OperationRegistry:
    def __init__(self) -> None:
        self._handlers: dict[str, HandlerRegistration] = {}

    def register(
        self,
        operation: str,
        handler: OperationHandler,
        *,
        capabilities: frozenset[str] | None = None,
        composable: bool | None = None,
    ) -> None:
        if not operation or operation in self._handlers:
            raise ValueError(f"Operation handler already registered or empty: {operation!r}")
        self._handlers[operation] = HandlerRegistration(
            handler=handler,
            capabilities=capabilities if capabilities is not None else getattr(handler, "capabilities", frozenset()),
            composable=bool(getattr(handler, "composable", False) if composable is None else composable),
        )

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        name = str(operation.get("handler") or operation.get("operation") or "")
        registration = self._handlers.get(name) or self._handlers.get(str(operation.get("operation", "")))
        if registration is None:
            from .operation_executor import OperationResult

            return OperationResult(
                operation_id=str(operation.get("operation_id", "")),
                node_id=operation.get("node_id"),
                source_id=str(operation.get("source_id", "")),
                operation=str(operation.get("operation", "")),
                requested_value=operation.get("value"),
                actual_value=None,
                status="unsupported",
                message=f"No registered handler for operation: {name}",
                error_code="RENDER_OPERATION_FAILED",
                expected_effects=dict(operation.get("expected_effects", {})),
                idempotency_key=str(operation.get("idempotency_key", "")),
                origin_intent_id=str(operation.get("origin_intent_id", "")),
            )
        required = set(operation.get("preconditions", {}).get("required_capabilities", []))
        if not required.issubset(registration.capabilities):
            raise DocumentEngineError(
                "Operation handler lacks a required capability.",
                code="RENDER_OPERATION_FAILED",
                category="render",
                details={"operation": name, "required": sorted(required), "available": sorted(registration.capabilities)},
            )
        return registration.handler.execute(operation, locator_or_indexes)

    def names(self) -> frozenset[str]:
        return frozenset(self._handlers)

    def capabilities(self) -> frozenset[str]:
        return frozenset(value for item in self._handlers.values() for value in item.capabilities)

    def registration(self, name: str) -> HandlerRegistration | None:
        return self._handlers.get(name)


class LegacyOperationHandler:
    capabilities = frozenset({"base.style", "base.layout"})
    composable = True

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        from .operation_executor import _execute_legacy_operation

        return _execute_legacy_operation(operation, locator_or_indexes)


_DEFAULT: OperationRegistry | None = None


def default_operation_registry() -> OperationRegistry:
    global _DEFAULT
    if _DEFAULT is not None:
        return _DEFAULT
    from .ooxml_operations import register_refinement_handlers

    registry = OperationRegistry()
    legacy = LegacyOperationHandler()
    for name in {
        "apply_paragraph_style", "apply_table_style", "set_keep_with_next", "set_keep_together",
        "set_page_break_before", "set_alignment", "clear_direct_formatting", "suppress_style_numbering",
        "preserve_object", "set_text", "resize_images", "repeat_table_header",
    }:
        registry.register(name, legacy)
    register_refinement_handlers(registry)
    _DEFAULT = registry
    return registry


def registered_operation_names() -> frozenset[str]:
    return default_operation_registry().names()
