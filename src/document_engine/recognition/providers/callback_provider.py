from __future__ import annotations

import json
from typing import Any, Callable, Mapping

from document_engine.contracts.decision import StructureDecisionRequest, StructureDecisionResponse
from document_engine.utils.errors import DecisionContractError


class CallbackDecisionProvider:
    """Inject a process-local classifier callable without leaking its objects downstream."""

    provider_type = "callback"

    def __init__(self, callback: Callable[[StructureDecisionRequest], StructureDecisionResponse | Mapping[str, Any]], max_response_bytes: int = 10 * 1024 * 1024) -> None:
        self.callback = callback
        self.max_response_bytes = max_response_bytes

    def decide(self, request: StructureDecisionRequest) -> StructureDecisionResponse:
        request.validate()
        result = self.callback(request)
        if isinstance(result, StructureDecisionResponse):
            response = result
        elif isinstance(result, Mapping):
            if len(json.dumps(result, ensure_ascii=False).encode("utf-8")) > self.max_response_bytes:
                raise DecisionContractError("Callback decision response exceeds the configured size limit.")
            response = StructureDecisionResponse.from_dict(result, request=request, validate=False)
        else:
            raise DecisionContractError("Callback must return a neutral response contract or mapping.")
        response.validate(request)
        return response
