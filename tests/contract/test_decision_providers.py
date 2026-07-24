import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from document_engine.contracts.decision import StructureDecisionRequest
from document_engine.raw.extractor import extract_raw_document
from document_engine.recognition.decision_orchestrator import build_decision_request
from document_engine.recognition.feature_builder import build_feature_report
from document_engine.recognition.providers.callback_provider import CallbackDecisionProvider
from document_engine.recognition.providers.composite_provider import CompositeDecisionProvider
from document_engine.recognition.providers.file_provider import FileDecisionProvider
from document_engine.recognition.providers.openai_provider import OpenAIProvider
from document_engine.recognition.providers.rule_only import RuleOnlyDecisionProvider
from document_engine.recognition.rule_evidence import generate_rule_evidence
from document_engine.utils.errors import DecisionContractError


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def decision_request() -> StructureDecisionRequest:
    raw = extract_raw_document(ROOT / "examples" / "enterprise" / "input.docx")
    features = build_feature_report(raw)
    return build_decision_request(raw, features, generate_rule_evidence(features))


def test_file_and_callback_providers_share_neutral_contract(tmp_path: Path, decision_request: StructureDecisionRequest) -> None:
    expected = RuleOnlyDecisionProvider().decide(decision_request)
    response_path = tmp_path / "decision_response.json"
    response_path.write_text(json.dumps(expected.to_dict(), ensure_ascii=False), encoding="utf-8")

    replayed = FileDecisionProvider(response_path).decide(decision_request)
    callback = CallbackDecisionProvider(lambda _request: expected.to_dict()).decide(decision_request)

    assert replayed.to_dict() == callback.to_dict() == expected.to_dict()


def test_response_hash_mismatch_is_rejected(decision_request: StructureDecisionRequest) -> None:
    response = RuleOnlyDecisionProvider().decide(decision_request)
    response.request_hash = "sha256:wrong"

    with pytest.raises(DecisionContractError) as caught:
        response.validate(decision_request)

    assert caught.value.code == "DECISION_REQUEST_HASH_MISMATCH"


def test_openai_adapter_translates_responses_api_json(decision_request: StructureDecisionRequest) -> None:
    expected = RuleOnlyDecisionProvider().decide(decision_request)
    calls = []

    class Responses:
        def create(self, **kwargs):
            calls.append(kwargs)
            payload = {"decisions": [item.to_dict() for item in expected.decisions], "warnings": []}
            return SimpleNamespace(output_text=json.dumps(payload, ensure_ascii=False))

    client = SimpleNamespace(responses=Responses())
    actual = OpenAIProvider(model="test-model", client=client, batch_size=1000).decide(decision_request)

    assert [item.to_dict() for item in actual.decisions] == [item.to_dict() for item in expected.decisions]
    assert calls[0]["model"] == "test-model"
    assert calls[0]["text"]["format"]["type"] == "json_schema"
    assert calls[0]["store"] is False


def test_composite_provider_reuses_request_hash_cache(decision_request: StructureDecisionRequest) -> None:
    cache = {}
    calls = []

    class Primary:
        provider_type = "counting"

        def decide(self, request):
            calls.append(request.request_hash)
            return RuleOnlyDecisionProvider().decide(request)

    provider = CompositeDecisionProvider(
        Primary(),
        cache_get=cache.get,
        cache_put=cache.__setitem__,
    )
    first = provider.decide(decision_request)
    second = provider.decide(decision_request)

    assert first.to_dict() == second.to_dict()
    assert calls == [decision_request.request_hash]
    assert provider.audit_log[-1]["code"] == "decision_cache_hit"


def test_permissive_composite_fallback_is_explicitly_audited(decision_request: StructureDecisionRequest) -> None:
    class FailingPrimary:
        provider_type = "unavailable-ai"

        def decide(self, _request):
            raise RuntimeError("provider unavailable")

    provider = CompositeDecisionProvider(
        FailingPrimary(),
        fallback=RuleOnlyDecisionProvider(),
        permissive_fallback=True,
    )
    response = provider.decide(decision_request)

    assert response.warnings[-1]["code"] == "provider_fallback_used"
    assert provider.audit_log[0]["code"] == "decision_primary_failed"
    assert provider.audit_log[-1]["code"] == "decision_fallback_used"
