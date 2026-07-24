from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from document_engine.contracts.decision import (
    RESPONSE_SCHEMA_VERSION,
    StructureDecisionRequest,
    StructureDecisionResponse,
)
from document_engine.utils.errors import DecisionContractError, DocumentEngineError


AGENT_SKILL_INTERFACE_VERSION = "wordformatter-agent-skill-v1"


@dataclass(frozen=True)
class AgentSkillInvocation:
    """Framework-neutral invocation envelope reserved for a future Agent Skill."""

    skill_name: str
    decision_request: StructureDecisionRequest

    def to_dict(self) -> dict[str, Any]:
        return {
            "interface_version": AGENT_SKILL_INTERFACE_VERSION,
            "operation": "decide_document_structure",
            "skill_name": self.skill_name,
            "decision_request": self.decision_request.to_dict(),
            "expected_response_schema": RESPONSE_SCHEMA_VERSION,
        }


class AgentSkillDecisionProvider:
    """Validated Agent Skill bridge that is disabled unless explicitly enabled in code."""

    provider_type = "agent-skill"

    def __init__(
        self,
        invoke: Callable[[Mapping[str, Any]], StructureDecisionResponse | Mapping[str, Any]],
        *,
        skill_name: str,
        enabled: bool = False,
        max_request_bytes: int = 20 * 1024 * 1024,
        max_response_bytes: int = 10 * 1024 * 1024,
    ) -> None:
        if not skill_name.strip():
            raise ValueError("skill_name is required.")
        self.invoke = invoke
        self.skill_name = skill_name.strip()
        self.enabled = enabled
        self.max_request_bytes = max(1, int(max_request_bytes))
        self.max_response_bytes = max(1, int(max_response_bytes))

    def decide(self, request: StructureDecisionRequest) -> StructureDecisionResponse:
        request.validate()
        if not self.enabled:
            raise DocumentEngineError(
                "Agent Skill provider is reserved and disabled.",
                code="AGENT_SKILL_DISABLED",
                category="provider",
            )
        invocation = AgentSkillInvocation(self.skill_name, request).to_dict()
        if _json_size(invocation) > self.max_request_bytes:
            raise DecisionContractError("Agent Skill invocation exceeds the configured size limit.")
        result = self.invoke(invocation)
        if isinstance(result, StructureDecisionResponse):
            response = result
        elif isinstance(result, Mapping):
            payload = result.get("decision_response", result)
            if not isinstance(payload, Mapping):
                raise DecisionContractError("Agent Skill decision_response must be a JSON object.")
            if _json_size(payload) > self.max_response_bytes:
                raise DecisionContractError("Agent Skill response exceeds the configured size limit.")
            response = StructureDecisionResponse.from_dict(payload, request=request, validate=False)
        else:
            raise DecisionContractError("Agent Skill must return the neutral response contract or a mapping.")
        if _json_size(response.to_dict()) > self.max_response_bytes:
            raise DecisionContractError("Agent Skill response exceeds the configured size limit.")
        response.validate(request)
        return response


def _json_size(value: Mapping[str, Any]) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
