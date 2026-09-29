import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from document_engine.contracts.decision import StructureDecisionRequest
from document_engine.raw.extractor import extract_raw_document
from document_engine.recognition.decision_orchestrator import build_decision_request
from document_engine.recognition.feature_builder import build_feature_report
from document_engine.recognition.prompt_builder import build_provider_prompt
from document_engine.recognition.providers.callback_provider import (
    CallbackDecisionProvider,
)
from document_engine.recognition.providers.composite_provider import (
    CompositeDecisionProvider,
)
from document_engine.recognition.providers.file_provider import FileDecisionProvider
from document_engine.recognition.providers.openai_compatible_provider import (
    OpenAICompatibleProvider,
)
from document_engine.recognition.providers.openai_provider import OpenAIProvider
from document_engine.recognition.providers.rule_only import RuleOnlyDecisionProvider
from document_engine.recognition.rule_evidence import generate_rule_evidence
from document_engine.utils.errors import DecisionContractError, DocumentEngineError


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def decision_request() -> StructureDecisionRequest:
    raw = extract_raw_document(ROOT / "examples" / "enterprise" / "input.docx")
    features = build_feature_report(raw)
    return build_decision_request(raw, features, generate_rule_evidence(features))


def test_file_and_callback_providers_share_neutral_contract(
    tmp_path: Path, decision_request: StructureDecisionRequest
) -> None:
    expected = RuleOnlyDecisionProvider().decide(decision_request)
    response_path = tmp_path / "decision_response.json"
    response_path.write_text(
        json.dumps(expected.to_dict(), ensure_ascii=False), encoding="utf-8"
    )

    replayed = FileDecisionProvider(response_path).decide(decision_request)
    callback = CallbackDecisionProvider(lambda _request: expected.to_dict()).decide(
        decision_request
    )

    assert replayed.to_dict() == callback.to_dict() == expected.to_dict()


def test_response_hash_mismatch_is_rejected(
    decision_request: StructureDecisionRequest,
) -> None:
    response = RuleOnlyDecisionProvider().decide(decision_request)
    response.request_hash = "sha256:wrong"

    with pytest.raises(DecisionContractError) as caught:
        response.validate(decision_request)

    assert caught.value.code == "DECISION_REQUEST_HASH_MISMATCH"


def test_openai_adapter_translates_responses_api_json(
    decision_request: StructureDecisionRequest,
) -> None:
    expected = RuleOnlyDecisionProvider().decide(decision_request)
    calls = []

    class Responses:
        def create(self, **kwargs):
            calls.append(kwargs)
            payload = {
                "decisions": [item.to_dict() for item in expected.decisions],
                "warnings": [],
            }
            return SimpleNamespace(output_text=json.dumps(payload, ensure_ascii=False))

    client = SimpleNamespace(responses=Responses())
    actual = OpenAIProvider(model="test-model", client=client, batch_size=1000).decide(
        decision_request
    )

    assert [item.to_dict() for item in actual.decisions] == [
        item.to_dict() for item in expected.decisions
    ]
    assert calls[0]["model"] == "test-model"
    assert calls[0]["text"]["format"]["type"] == "json_schema"
    assert calls[0]["store"] is False


def test_dashscope_alias_uses_compatible_chat_json_mode(
    decision_request: StructureDecisionRequest,
) -> None:
    expected = RuleOnlyDecisionProvider().decide(decision_request)
    calls = []

    class Completions:
        def create(self, **kwargs):
            calls.append(kwargs)
            payload = {
                "decisions": [item.to_dict() for item in expected.decisions],
                "warnings": [],
            }
            message = SimpleNamespace(content=json.dumps(payload, ensure_ascii=False))
            return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    client = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    provider = OpenAICompatibleProvider.from_config(
        "dashscope",
        {"batch_size": 1000},
        client=client,
        environ={},
    )
    actual = provider.decide(decision_request)

    assert actual.provider.provider_type == "dashscope"
    assert actual.provider.model == "qwen-plus"
    assert calls[0]["response_format"] == {"type": "json_object"}
    assert calls[0]["messages"][0]["role"] == "system"
    assert "EXAMPLE JSON OUTPUT" in calls[0]["messages"][1]["content"]
    assert '"alternatives":[]' in calls[0]["messages"][1]["content"]
    assert "store" not in calls[0]


def test_chat_provider_disables_thinking_and_emits_safe_batch_events(
    decision_request: StructureDecisionRequest,
) -> None:
    expected = RuleOnlyDecisionProvider().decide(decision_request)
    calls = []
    events = []

    class Completions:
        def create(self, **kwargs):
            calls.append(kwargs)
            payload = {
                "decisions": [item.to_dict() for item in expected.decisions],
                "warnings": [],
            }
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content=json.dumps(payload, ensure_ascii=False)
                        )
                    )
                ]
            )

    provider = OpenAICompatibleProvider.from_config(
        "openai-compatible",
        {
            "model": "deepseek-model",
            "base_url": "https://api.deepseek.example/v1",
            "batch_size": 1000,
            "thinking_mode": "disabled",
        },
        client=SimpleNamespace(chat=SimpleNamespace(completions=Completions())),
        environ={},
        event_sink=events.append,
    )

    provider.decide(decision_request)

    assert calls[0]["extra_body"] == {"thinking": {"type": "disabled"}}
    assert [item["event"] for item in events] == ["batch_started", "batch_completed"]
    assert events[0]["thinking_mode"] == "disabled"
    encoded = json.dumps(events, ensure_ascii=False)
    assert "Authorization" not in encoded
    assert "api_key" not in encoded.casefold()


def test_provider_prompt_spells_out_complete_json_contract(
    decision_request: StructureDecisionRequest,
) -> None:
    prompt = build_provider_prompt(decision_request, decision_request.blocks[:2])

    assert "Return one valid JSON object only" in prompt
    assert "all six fields" in prompt
    for field in [
        "source_id",
        "role",
        "level",
        "confidence",
        "reason_codes",
        "alternatives",
    ]:
        assert field in prompt
    assert "For every non-heading role, level must be null" in prompt
    assert "do not copy its source IDs" in prompt


def test_openai_compatible_retries_invalid_contract_then_succeeds(
    decision_request: StructureDecisionRequest,
) -> None:
    expected = RuleOnlyDecisionProvider().decide(decision_request)
    calls = []

    class Completions:
        def create(self, **kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                payload = {
                    "decisions": [
                        {
                            "source_id": expected.decisions[0].source_id,
                            "role": expected.decisions[0].role,
                        }
                    ],
                    "warnings": [],
                }
            else:
                payload = {
                    "decisions": [item.to_dict() for item in expected.decisions],
                    "warnings": [],
                }
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content=json.dumps(payload, ensure_ascii=False)
                        )
                    )
                ]
            )

    provider = OpenAICompatibleProvider.from_config(
        "dashscope",
        {"batch_size": 1000, "max_retries": 1},
        client=SimpleNamespace(chat=SimpleNamespace(completions=Completions())),
        environ={},
    )

    actual = provider.decide(decision_request)

    assert len(calls) == 2
    assert actual.to_dict()["decisions"] == expected.to_dict()["decisions"]
    retry_prompt = calls[1]["messages"][1]["content"]
    assert "CORRECTION FOR THIS RETRY" in retry_prompt
    assert "alternatives" in retry_prompt
    assert "confidence" in retry_prompt
    assert "level" in retry_prompt
    assert "reason_codes" in retry_prompt


def test_openai_compatible_retries_incomplete_batch_coverage(
    decision_request: StructureDecisionRequest,
) -> None:
    expected = RuleOnlyDecisionProvider().decide(decision_request)
    calls = []

    class Completions:
        def create(self, **kwargs):
            calls.append(kwargs)
            decisions = [item.to_dict() for item in expected.decisions]
            if len(calls) == 1:
                decisions = decisions[:-1]
            payload = {"decisions": decisions, "warnings": []}
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content=json.dumps(payload, ensure_ascii=False)
                        )
                    )
                ]
            )

    provider = OpenAICompatibleProvider.from_config(
        "dashscope",
        {"batch_size": 1000, "max_retries": 1},
        client=SimpleNamespace(chat=SimpleNamespace(completions=Completions())),
        environ={},
    )

    actual = provider.decide(decision_request)

    assert len(calls) == 2
    assert actual.to_dict()["decisions"] == expected.to_dict()["decisions"]
    assert "missing_source_ids" in calls[1]["messages"][1]["content"]


def test_openai_compatible_retry_identifies_block_role_constraint(
    decision_request: StructureDecisionRequest,
) -> None:
    expected = RuleOnlyDecisionProvider().decide(decision_request)
    blocks = {str(item["source_id"]): item for item in decision_request.blocks}
    target_index = next(
        index
        for index, decision in enumerate(expected.decisions)
        if any(
            not role.startswith("heading.level_")
            and role not in set(blocks[decision.source_id].get("allowed_roles", []))
            for role in decision_request.allowed_roles
        )
    )
    target = expected.decisions[target_index]
    disallowed_role = next(
        role
        for role in decision_request.allowed_roles
        if not role.startswith("heading.level_")
        and role not in set(blocks[target.source_id]["allowed_roles"])
    )
    calls = []

    class Completions:
        def create(self, **kwargs):
            calls.append(kwargs)
            decisions = [item.to_dict() for item in expected.decisions]
            if len(calls) == 1:
                decisions[target_index]["role"] = disallowed_role
                decisions[target_index]["level"] = None
            payload = {"decisions": decisions, "warnings": []}
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content=json.dumps(payload, ensure_ascii=False)
                        )
                    )
                ]
            )

    provider = OpenAICompatibleProvider.from_config(
        "dashscope",
        {"batch_size": 1000, "max_retries": 1},
        client=SimpleNamespace(chat=SimpleNamespace(completions=Completions())),
        environ={},
    )

    provider.decide(decision_request)

    correction = calls[1]["messages"][1]["content"].split(
        "CORRECTION FOR THIS RETRY:", 1
    )[1]
    assert target.source_id in correction
    assert "allowed_roles" in correction
    assert blocks[target.source_id]["allowed_roles"][0] in correction


def test_openai_compatible_failure_preserves_safe_contract_details(
    decision_request: StructureDecisionRequest,
) -> None:
    expected = RuleOnlyDecisionProvider().decide(decision_request)
    blocks = {str(item["source_id"]): item for item in decision_request.blocks}
    target_index = next(
        index
        for index, decision in enumerate(expected.decisions)
        if any(
            not role.startswith("heading.level_")
            and role not in set(blocks[decision.source_id].get("allowed_roles", []))
            for role in decision_request.allowed_roles
        )
    )
    target = expected.decisions[target_index]
    disallowed_role = next(
        role
        for role in decision_request.allowed_roles
        if not role.startswith("heading.level_")
        and role not in set(blocks[target.source_id]["allowed_roles"])
    )
    events = []

    class Completions:
        def create(self, **_kwargs):
            decisions = [item.to_dict() for item in expected.decisions]
            decisions[target_index]["role"] = disallowed_role
            decisions[target_index]["level"] = None
            payload = {"decisions": decisions, "warnings": []}
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content=json.dumps(payload, ensure_ascii=False)
                        )
                    )
                ]
            )

    provider = OpenAICompatibleProvider.from_config(
        "dashscope",
        {"batch_size": 1000, "max_retries": 0},
        client=SimpleNamespace(chat=SimpleNamespace(completions=Completions())),
        environ={},
        event_sink=events.append,
    )

    with pytest.raises(DocumentEngineError) as caught:
        provider.decide(decision_request)

    details = caught.value.details["contract_details"]
    assert details["source_id"] == target.source_id
    assert details["role"] == disallowed_role
    assert details["allowed_roles"] == blocks[target.source_id]["allowed_roles"]
    assert events[-1]["source_ids"] == [target.source_id]
    assert events[-1]["error_code"] == "DECISION_SCHEMA_INVALID"


def test_openai_compatible_rejects_empty_reasons_and_all_zero_confidence(
    decision_request: StructureDecisionRequest,
) -> None:
    expected = RuleOnlyDecisionProvider().decide(decision_request)

    class Completions:
        def create(self, **_kwargs):
            decisions = [item.to_dict() for item in expected.decisions]
            for item in decisions:
                item["confidence"] = 0.0
                item["reason_codes"] = []
            payload = {"decisions": decisions, "warnings": []}
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content=json.dumps(payload, ensure_ascii=False)
                        )
                    )
                ]
            )

    provider = OpenAICompatibleProvider.from_config(
        "dashscope",
        {"batch_size": 1000, "max_retries": 1},
        client=SimpleNamespace(chat=SimpleNamespace(completions=Completions())),
        environ={},
    )

    with pytest.raises(DocumentEngineError) as caught:
        provider.decide(decision_request)

    assert caught.value.code == "AI_PROVIDER_RESPONSE_INVALID"


def test_composite_provider_reuses_request_hash_cache(
    decision_request: StructureDecisionRequest,
) -> None:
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


def test_permissive_composite_fallback_is_explicitly_audited(
    decision_request: StructureDecisionRequest,
) -> None:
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


# End of provider contract tests.
