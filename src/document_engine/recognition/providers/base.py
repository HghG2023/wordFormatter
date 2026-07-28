from __future__ import annotations

from typing import Protocol, runtime_checkable

from document_engine.contracts.decision import StructureDecisionRequest, StructureDecisionResponse


@runtime_checkable
class StructureDecisionProvider(Protocol):
    """Provider-neutral synchronous semantic decision interface."""

    provider_type: str

    def decide(self, request: StructureDecisionRequest) -> StructureDecisionResponse:
        """Return a response that exactly corresponds to request.request_hash."""

        ...
