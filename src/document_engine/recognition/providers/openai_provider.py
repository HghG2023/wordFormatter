from __future__ import annotations

import json
import os
import time
from typing import Any

from document_engine.contracts.decision import (
    DecisionProviderInfo,
    StructureDecision,
    StructureDecisionRequest,
    StructureDecisionResponse,
)
from document_engine.utils.errors import DecisionContractError, DocumentEngineError

from ..prompt_builder import build_provider_prompt


class OpenAIProvider:
    """Optional Responses API provider translated into the neutral decision schema."""

    provider_type = "openai"

    def __init__(
        self,
        *,
        model: str | None = None,
        api_key: str | None = None,
        timeout: float = 60.0,
        max_retries: int = 2,
        batch_size: int = 100,
        client: Any | None = None,
    ) -> None:
        self.model = model or os.getenv("OPENAI_MODEL", "")
        if not self.model:
            raise DocumentEngineError(
                "OpenAI model is not configured; pass model or set OPENAI_MODEL.",
                code="AI_PROVIDER_UNAVAILABLE",
                category="provider",
            )
        self.timeout = timeout
        self.max_retries = max_retries
        self.batch_size = max(1, batch_size)
        if client is not None:
            self.client = client
        else:
            key = api_key or os.getenv("OPENAI_API_KEY")
            if not key:
                raise DocumentEngineError(
                    "OPENAI_API_KEY is not configured.",
                    code="AI_PROVIDER_UNAVAILABLE",
                    category="provider",
                )
            try:
                from openai import OpenAI
            except ImportError as exc:
                raise DocumentEngineError(
                    "The optional openai package is not installed.",
                    code="AI_PROVIDER_UNAVAILABLE",
                    category="provider",
                ) from exc
            self.client = OpenAI(api_key=key, timeout=timeout, max_retries=max_retries)

    def decide(self, request: StructureDecisionRequest) -> StructureDecisionResponse:
        request.validate()
        decisions: list[StructureDecision] = []
        warnings: list[dict[str, Any]] = []
        for offset in range(0, len(request.blocks), self.batch_size):
            batch = request.blocks[offset : offset + self.batch_size]
            payload = self._request_batch(request, batch)
            decisions.extend(StructureDecision.from_dict(item) for item in payload.get("decisions", []))
            warnings.extend(dict(item) for item in payload.get("warnings", []))
        response = StructureDecisionResponse(
            request_hash=request.request_hash,
            provider=DecisionProviderInfo("openai", model=self.model, provider_version="responses-v1"),
            decisions=decisions,
            warnings=warnings,
        )
        response.validate(request)
        return response

    def _request_batch(self, request: StructureDecisionRequest, blocks: list[dict[str, Any]]) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = self.client.responses.create(
                    model=self.model,
                    instructions="Return provider-neutral document structure decisions as strict JSON.",
                    input=build_provider_prompt(request, blocks),
                    text={"format": _response_format()},
                    store=False,
                    timeout=self.timeout,
                )
                output_text = getattr(response, "output_text", None)
                if not isinstance(output_text, str) or len(output_text.encode("utf-8")) > 10 * 1024 * 1024:
                    raise DecisionContractError("OpenAI response text is missing or exceeds the size limit.")
                payload = json.loads(output_text)
                if not isinstance(payload, dict):
                    raise DecisionContractError("OpenAI response must be a JSON object.")
                return payload
            except (json.JSONDecodeError, DecisionContractError) as exc:
                last_error = exc
                break
            except Exception as exc:  # SDK-specific exceptions stay inside this adapter.
                last_error = exc
                if attempt < self.max_retries:
                    time.sleep(min(0.25 * (2**attempt), 1.0))
        raise DocumentEngineError(
            "OpenAI decision request failed or returned an invalid response.",
            code="AI_PROVIDER_RESPONSE_INVALID",
            category="provider",
            details={"error_type": type(last_error).__name__ if last_error else "unknown"},
        ) from last_error


def _response_format() -> dict[str, Any]:
    return {
        "type": "json_schema",
        "name": "structure_decision_batch",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "decisions": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "source_id": {"type": "string"},
                            "role": {"type": "string"},
                            "level": {"type": ["integer", "null"]},
                            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                            "reason_codes": {"type": "array", "items": {"type": "string"}},
                            "alternatives": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
                        },
                        "required": ["source_id", "role", "level", "confidence", "reason_codes", "alternatives"],
                        "additionalProperties": False,
                    },
                },
                "warnings": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
            },
            "required": ["decisions", "warnings"],
            "additionalProperties": False,
        },
    }
