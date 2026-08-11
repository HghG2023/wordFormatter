import json

import pytest

from document_engine.cli.main import _config_from_args, _load_provider_config, build_parser
from document_engine.contracts.job_manifest import EngineConfig
from document_engine.recognition.providers.openai_compatible_provider import OpenAICompatibleSettings
from document_engine.utils.errors import DocumentEngineError


def _process_args(*extra: str):
    return build_parser().parse_args(["process", "--input", "input.docx", "--output", "output", *extra])


def test_dashscope_provider_implies_permissive_hybrid_mode() -> None:
    config = _config_from_args(_process_args("--provider", "dashscope"))

    assert config.provider_type == "dashscope"
    assert config.recognition_mode == "hybrid-permissive"
    assert config.strictness == "permissive"


def test_rules_remain_the_zero_configuration_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WORDFORMATTER_AI_PROVIDER", raising=False)

    config = _config_from_args(_process_args())

    assert config.provider_type == "rule-only"
    assert config.recognition_mode == "rules-only"


def test_provider_can_be_selected_with_one_environment_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WORDFORMATTER_AI_PROVIDER", "aliyun")

    config = _config_from_args(_process_args())

    assert config.provider_type == "dashscope"
    assert config.recognition_mode == "hybrid-permissive"


def test_dashscope_profile_has_safe_non_secret_defaults() -> None:
    settings = OpenAICompatibleSettings.resolve("dashscope", environ={})

    assert settings.model == "qwen-plus"
    assert settings.base_url == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    assert settings.api_key_env == "DASHSCOPE_API_KEY"
    assert not hasattr(settings, "api_key")


def test_generic_provider_reads_standard_environment() -> None:
    settings = OpenAICompatibleSettings.resolve(
        "openai-compatible",
        environ={
            "WORDFORMATTER_AI_MODEL": "local-model",
            "WORDFORMATTER_AI_BASE_URL": "http://127.0.0.1:8000/v1",
        },
    )

    assert settings.model == "local-model"
    assert settings.base_url == "http://127.0.0.1:8000/v1"
    assert settings.thinking_mode == "provider_default"


def test_chat_provider_accepts_explicit_thinking_mode() -> None:
    settings = OpenAICompatibleSettings.resolve(
        "openai-compatible",
        {
            "model": "deepseek-model",
            "base_url": "https://api.deepseek.example/v1",
            "api_style": "chat-completions",
            "thinking_mode": "disabled",
        },
        environ={},
    )

    assert settings.thinking_mode == "disabled"


def test_responses_provider_rejects_vendor_thinking_mode() -> None:
    with pytest.raises(DocumentEngineError) as caught:
        OpenAICompatibleSettings.resolve(
            "openai",
            {"model": "model", "thinking_mode": "disabled"},
            environ={},
        )

    assert caught.value.code == "AI_PROVIDER_CONFIG_INVALID"


def test_remote_plain_http_provider_is_rejected() -> None:
    with pytest.raises(DocumentEngineError) as caught:
        OpenAICompatibleSettings.resolve(
            "openai-compatible",
            {"model": "model", "base_url": "http://example.com/v1"},
            environ={},
        )

    assert caught.value.code == "AI_PROVIDER_CONFIG_INVALID"


def test_provider_config_allows_key_environment_name_but_not_secret(tmp_path) -> None:
    valid = tmp_path / "valid.json"
    valid.write_text(json.dumps({"api_key_env": "MY_AI_KEY", "model": "model"}), encoding="utf-8")

    assert _load_provider_config(str(valid))["api_key_env"] == "MY_AI_KEY"

    invalid = tmp_path / "invalid.json"
    invalid.write_text(json.dumps({"api_key": "secret"}), encoding="utf-8")
    with pytest.raises(ValueError, match="must not contain secrets"):
        _load_provider_config(str(invalid))


def test_style_conflict_policy_defaults_to_stable_replacement_and_supports_block() -> None:
    assert EngineConfig().style_conflict_policy == "replace-template-owned"
    assert _config_from_args(_process_args()).style_conflict_policy == "replace-template-owned"
    assert _config_from_args(_process_args("--style-conflict-policy", "block")).style_conflict_policy == "block"

    with pytest.raises(ValueError, match="Unsupported style_conflict_policy"):
        EngineConfig(style_conflict_policy="remap").validate()
