from __future__ import annotations

from typing import Callable, Dict

from document_engine.contracts.decision import StructureDecisionRequest, StructureDecisionResponse
from document_engine.utils.errors import DocumentEngineError

from .base import StructureDecisionProvider


class CompositeDecisionProvider:
    """Apply replay cache, primary provider, and explicit audited fallback policy."""

    provider_type = "composite"

    def __init__(
        self,
        primary: StructureDecisionProvider,
        *,
        fallback: StructureDecisionProvider | None = None,
        cache_get: Callable[[str], StructureDecisionResponse | None] | None = None,
        cache_put: Callable[[str, StructureDecisionResponse], None] | None = None,
        permissive_fallback: bool = False,
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.cache_get = cache_get
        self.cache_put = cache_put
        self.permissive_fallback = permissive_fallback
        self.audit_log: list[Dict[str, object]] = []

    def decide(self, request: StructureDecisionRequest) -> StructureDecisionResponse:
        request.validate()
        if self.cache_get:
            cached = self.cache_get(request.request_hash)
            if cached is not None:
                cached.validate(request)
                self.audit_log.append({"code": "decision_cache_hit", "status": "success", "request_hash": request.request_hash})
                return cached
        try:
            response = self.primary.decide(request)
        except Exception as exc:
            self.audit_log.append(
                {
                    "code": "decision_primary_failed",
                    "status": "failed",
                    "provider": getattr(self.primary, "provider_type", type(self.primary).__name__),
                    "error_type": type(exc).__name__,
                }
            )
            if not self.permissive_fallback or self.fallback is None:
                if isinstance(exc, DocumentEngineError):
                    raise
                raise DocumentEngineError("Primary decision provider failed.", code="AI_PROVIDER_UNAVAILABLE", category="provider") from exc
            response = self.fallback.decide(request)
            response.warnings.append(
                {
                    "code": "provider_fallback_used",
                    "primary_provider": getattr(self.primary, "provider_type", type(self.primary).__name__),
                    "fallback_provider": getattr(self.fallback, "provider_type", type(self.fallback).__name__),
                }
            )
            self.audit_log.append({"code": "decision_fallback_used", "status": "review_required"})
        response.validate(request)
        if self.cache_put:
            self.cache_put(request.request_hash, response)
        return response
