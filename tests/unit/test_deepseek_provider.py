from copy import deepcopy
from pathlib import Path

from document_engine.contracts.decision import DecisionProviderInfo, StructureDecisionResponse
from document_engine.raw.extractor import extract_raw_document
from document_engine.recognition.decision_orchestrator import build_decision_request
from document_engine.recognition.feature_builder import build_feature_report
from document_engine.recognition.providers.deepseek_provider import DeepSeekHybridDecisionProvider
from document_engine.recognition.providers.rule_only import RuleOnlyDecisionProvider
from document_engine.recognition.providers.openai_compatible_provider import OpenAICompatibleProvider
from document_engine.recognition.rule_evidence import generate_rule_evidence
from document_engine.utils.errors import DocumentEngineError
import pytest


ROOT = Path(__file__).resolve().parents[2]


def test_deepseek_does_not_read_generic_api_key_environment() -> None:
    with pytest.raises(DocumentEngineError) as caught:
        OpenAICompatibleProvider.from_config("deepseek", environ={"WORDFORMATTER_AI_API_KEY": "must-not-be-used"})
    assert caught.value.code == "AI_PROVIDER_UNAVAILABLE"


def _request():
    raw = extract_raw_document(ROOT / "examples" / "enterprise" / "input.docx")
    features = build_feature_report(raw)
    return build_decision_request(raw, features, generate_rule_evidence(features))


class StaticProvider:
    def __init__(self, response, model):
        self.response = response
        self.model = model
        self.provider_type = "deepseek"
        self.last_response_metadata = {"model": model, "system_fingerprint": f"fp-{model}"}

    def decide(self, request):
        decisions = [deepcopy(item) for item in self.response.decisions if any(block["source_id"] == item.source_id for block in request.blocks)]
        return StructureDecisionResponse(request.request_hash, DecisionProviderInfo("deepseek", self.model), decisions)


def test_deepseek_flash_rule_agreement_passes_without_review() -> None:
    request = _request()
    rules = RuleOnlyDecisionProvider().decide(request)
    for item in rules.decisions:
        item.confidence = 0.99
    provider = DeepSeekHybridDecisionProvider(StaticProvider(rules, "deepseek-flash"), StaticProvider(rules, "deepseek-v4-pro"))

    response = provider.decide(request)

    assert not [item for item in response.warnings if item.get("code") == "REVIEW_REQUIRED"]
    assert "deepseek-flash" in response.provider.model
    assert "fingerprint=" in response.provider.provider_version


def test_deepseek_low_confidence_escalates_and_uncertain_result_reviews() -> None:
    request = _request()
    rules = RuleOnlyDecisionProvider().decide(request)
    flash = deepcopy(rules)
    flash.decisions[0].confidence = 0.70
    pro = deepcopy(rules)
    pro.decisions[0].confidence = 0.90
    provider = DeepSeekHybridDecisionProvider(StaticProvider(flash, "deepseek-flash"), StaticProvider(pro, "deepseek-v4-pro"))

    response = provider.decide(request)

    reviews = [item for item in response.warnings if item.get("code") == "REVIEW_REQUIRED"]
    assert any(item["source_id"] == rules.decisions[0].source_id for item in reviews)
    assert any(item["reason"] == "PRO_UNCERTAIN" for item in reviews)


def test_deepseek_unavailable_falls_back_only_with_explicit_reviews() -> None:
    request = _request()

    class Failing:
        provider_type = "deepseek"
        model = "deepseek-flash"

        def decide(self, _request):
            raise RuntimeError("offline")

    rules = RuleOnlyDecisionProvider().decide(request)
    response = DeepSeekHybridDecisionProvider(Failing(), Failing()).decide(request)

    assert [item.to_dict() for item in response.decisions] == [item.to_dict() for item in rules.decisions]
    assert any(item.get("code") == "DEEPSEEK_PROVIDER_DEGRADED" for item in response.warnings)
    assert any(item.get("code") == "REVIEW_REQUIRED" for item in response.warnings)


def test_flash_contract_failure_escalates_entire_request_to_pro_and_reviews() -> None:
    request = _request()
    rules = RuleOnlyDecisionProvider().decide(request)

    class FailingFlash:
        provider_type = "deepseek"
        model = "deepseek-flash"

        def decide(self, _request):
            raise RuntimeError("schema failure")

    response = DeepSeekHybridDecisionProvider(FailingFlash(), StaticProvider(rules, "deepseek-v4-pro")).decide(request)

    assert any(item.get("code") == "DEEPSEEK_FLASH_INVALID" for item in response.warnings)
    assert any(item.get("reason") == "FLASH_CONTRACT_FAILURE_ESCALATED_TO_PRO" for item in response.warnings)
