from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from document_engine.contracts.decision import (
    DecisionProviderInfo,
    StructureDecision,
    StructureDecisionRequest,
    StructureDecisionResponse,
)
from document_engine.utils.errors import DocumentEngineError

from .base import StructureDecisionProvider
from .openai_compatible_provider import OpenAICompatibleProvider
from .rule_only import RuleOnlyDecisionProvider


@dataclass(frozen=True)
class DeepSeekPolicy:
    flash_confidence: float = 0.95
    flash_margin: float = 0.15
    pro_confidence: float = 0.97
    pro_relation_margin: float = 0.20
    calibrated: bool = False


class DeepSeekHybridDecisionProvider:
    """Rules-constrained Flash/Pro semantic classifier.

    The provider never edits content. It returns the neutral decision contract and
    emits explicit review warnings for every conclusion that cannot safely pass.
    """

    provider_type = "deepseek"

    def __init__(
        self,
        flash: StructureDecisionProvider,
        pro: StructureDecisionProvider,
        *,
        rules: StructureDecisionProvider | None = None,
        policy: DeepSeekPolicy | None = None,
    ) -> None:
        self.flash = flash
        self.pro = pro
        self.rules = rules or RuleOnlyDecisionProvider()
        self.policy = policy or DeepSeekPolicy()

    @classmethod
    def from_config(
        cls,
        config: Mapping[str, Any] | None = None,
        *,
        client_factory: Callable[[str], Any] | None = None,
        environ: Mapping[str, str] | None = None,
        event_sink=None,
    ) -> "DeepSeekHybridDecisionProvider":
        values = dict(config or {})
        common = {
            key: values[key]
            for key in ("base_url", "api_key_env", "timeout", "max_retries", "batch_size", "max_response_bytes")
            if key in values
        }
        common.update({"api_style": "responses", "structured_output": "json-schema"})
        flash_model = str(values.get("flash_model", "deepseek-flash"))
        pro_model = str(values.get("pro_model", "deepseek-v4-pro"))
        flash = OpenAICompatibleProvider.from_config(
            "deepseek", {**common, "model": flash_model, "max_retries": 0},
            client=client_factory("flash") if client_factory else None,
            environ=environ, event_sink=event_sink,
        )
        pro = OpenAICompatibleProvider.from_config(
            "deepseek", {**common, "model": pro_model},
            client=client_factory("pro") if client_factory else None,
            environ=environ, event_sink=event_sink,
        )
        return cls(flash, pro)

    def decide(self, request: StructureDecisionRequest) -> StructureDecisionResponse:
        request.validate()
        rules = self.rules.decide(request)
        rule_index = {item.source_id: item for item in rules.decisions}
        hard_ids = _hard_fact_ids(request)
        warnings: list[dict[str, Any]] = []

        try:
            flash_response = self.flash.decide(request)
        except Exception as flash_error:
            try:
                pro_response = self.pro.decide(request)
            except Exception as pro_error:
                decisions = [StructureDecision.from_dict(item.to_dict()) for item in rules.decisions]
                for item in decisions:
                    if item.source_id not in hard_ids:
                        warnings.append(_review_warning(item.source_id, "DEEPSEEK_UNAVAILABLE", rules=item))
                warnings.append({
                    "code": "DEEPSEEK_PROVIDER_DEGRADED",
                    "flash_error_type": type(flash_error).__name__,
                    "pro_error_type": type(pro_error).__name__,
                })
                return _response(request, decisions, warnings, self.flash, self.pro, degraded=True)
            pro_index = {item.source_id: item for item in pro_response.decisions}
            decisions = []
            for block in request.blocks:
                source_id = str(block["source_id"])
                selected = rule_index[source_id] if source_id in hard_ids else pro_index[source_id]
                decisions.append(StructureDecision.from_dict(selected.to_dict()))
                if source_id not in hard_ids:
                    warnings.append(_review_warning(
                        source_id, "FLASH_CONTRACT_FAILURE_ESCALATED_TO_PRO",
                        rules=rule_index[source_id], pro=pro_index[source_id],
                    ))
            warnings.append({"code": "DEEPSEEK_FLASH_INVALID", "error_type": type(flash_error).__name__})
            return _response(request, decisions, [*pro_response.warnings, *warnings], self.flash, self.pro, degraded=True)

        flash_index = {item.source_id: item for item in flash_response.decisions}
        escalation_ids = {
            source_id
            for source_id, flash in flash_index.items()
            if _needs_pro(flash, rule_index[source_id], hard=source_id in hard_ids, policy=self.policy)
        }
        pro_index: dict[str, StructureDecision] = {}
        if escalation_ids:
            subset = _subset_request(request, escalation_ids)
            try:
                pro_index = {item.source_id: item for item in self.pro.decide(subset).decisions}
            except Exception as exc:
                warnings.append({"code": "DEEPSEEK_PRO_UNAVAILABLE", "error_type": type(exc).__name__, "source_ids": sorted(escalation_ids)})

        merged: list[StructureDecision] = []
        for block in request.blocks:
            source_id = str(block["source_id"])
            rule = rule_index[source_id]
            flash = flash_index[source_id]
            pro = pro_index.get(source_id)
            selected = pro or flash
            if source_id in hard_ids:
                selected = rule
            merged.append(StructureDecision.from_dict(selected.to_dict()))

            flash_agrees = flash.role == rule.role and flash.level == rule.level
            needs_review = False
            reason = ""
            if source_id in escalation_ids and pro is None:
                needs_review, reason = True, "PRO_RESULT_UNAVAILABLE"
            elif pro is not None and (
                pro.confidence < self.policy.pro_confidence
                or _candidate_margin(pro) < self.policy.pro_relation_margin
                or (source_id in hard_ids and (pro.role != rule.role or pro.level != rule.level))
            ):
                needs_review, reason = True, "PRO_UNCERTAIN"
            elif not self.policy.calibrated and not flash_agrees:
                needs_review, reason = True, "UNCALIBRATED_AI_ONLY"
            if needs_review:
                warnings.append(_review_warning(source_id, reason, rules=rule, flash=flash, pro=pro))

        response = _response(request, merged, [*flash_response.warnings, *warnings], self.flash, self.pro)
        response.validate(request)
        return response


def _response(
    request: StructureDecisionRequest,
    decisions: list[StructureDecision],
    warnings: list[dict[str, Any]],
    flash: StructureDecisionProvider,
    pro: StructureDecisionProvider,
    *,
    degraded: bool = False,
) -> StructureDecisionResponse:
    flash_model = str(getattr(flash, "model", "deepseek-flash"))
    pro_model = str(getattr(pro, "model", "deepseek-v4-pro"))
    flash_meta = dict(getattr(flash, "last_response_metadata", {}))
    pro_meta = dict(getattr(pro, "last_response_metadata", {}))
    fingerprint = ",".join(filter(None, [flash_meta.get("system_fingerprint", ""), pro_meta.get("system_fingerprint", "")]))
    return StructureDecisionResponse(
        request_hash=request.request_hash,
        provider=DecisionProviderInfo(
            "deepseek",
            model=f"{flash_meta.get('model') or flash_model}|{pro_meta.get('model') or pro_model}",
            provider_version=f"hybrid-v1;fingerprint={fingerprint or 'unavailable'};degraded={str(degraded).lower()}",
        ),
        decisions=decisions,
        warnings=warnings,
    )


def _hard_fact_ids(request: StructureDecisionRequest) -> set[str]:
    return {
        str(item.get("source_id"))
        for item in request.rule_evidence
        if item.get("hard_constraint") and item.get("source_id")
    }


def _candidate_margin(decision: StructureDecision) -> float:
    scores = [decision.confidence]
    for item in decision.alternatives:
        value = item.get("confidence", item.get("score"))
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            scores.append(float(value))
    scores.sort(reverse=True)
    return scores[0] - scores[1] if len(scores) > 1 else 1.0


def _binding_ambiguous(decision: StructureDecision) -> bool:
    suggestion = decision.binding_suggestion or {}
    candidates = suggestion.get("candidates", [])
    return isinstance(candidates, list) and len(candidates) > 1 and not suggestion.get("target_source_id")


def _needs_pro(flash: StructureDecision, rule: StructureDecision, *, hard: bool, policy: DeepSeekPolicy) -> bool:
    return (
        flash.confidence < policy.flash_confidence
        or (rule.confidence >= 0.80 and (flash.role != rule.role or flash.level != rule.level))
        or _candidate_margin(flash) < policy.flash_margin
        or _binding_ambiguous(flash)
        or (hard and (flash.role != rule.role or flash.level != rule.level))
    )


def _review_warning(
    source_id: str,
    reason: str,
    *,
    rules: StructureDecision,
    flash: StructureDecision | None = None,
    pro: StructureDecision | None = None,
) -> dict[str, Any]:
    return {
        "code": "REVIEW_REQUIRED",
        "reason": reason,
        "source_id": source_id,
        "rules": rules.to_dict(),
        "flash": flash.to_dict() if flash else None,
        "pro": pro.to_dict() if pro else None,
    }


def _subset_request(request: StructureDecisionRequest, source_ids: set[str]) -> StructureDecisionRequest:
    subset = StructureDecisionRequest(
        document_id=request.document_id,
        document_summary=dict(request.document_summary),
        allowed_roles=list(request.allowed_roles),
        blocks=[dict(item) for item in request.blocks if str(item.get("source_id")) in source_ids],
        context_windows=[dict(item) for item in request.context_windows],
        rule_evidence=[dict(item) for item in request.rule_evidence if str(item.get("source_id")) in source_ids],
        constraints=dict(request.constraints),
    ).finalize()
    subset.validate()
    return subset
