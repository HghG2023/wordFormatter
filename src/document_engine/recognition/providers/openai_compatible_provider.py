from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Mapping
from urllib.parse import urlsplit

from document_engine.contracts.decision import (
    DecisionProviderInfo,
    StructureDecision,
    StructureDecisionRequest,
    StructureDecisionResponse,
)
from document_engine.utils.errors import DecisionContractError, DocumentEngineError

from ..prompt_builder import build_provider_prompt


_ENV_NAME_PATTERN = re.compile(r"^[A-Z_][A-Z0-9_]*$")
_LOCAL_HTTP_HOSTS = {"127.0.0.1", "::1", "localhost"}


@dataclass(frozen=True)
class ProviderProfile:
    """Non-secret defaults for one OpenAI-compatible service."""

    provider_type: str
    api_key_env: str
    model_env: str
    base_url_env: str
    default_model: str = ""
    default_base_url: str = ""
    api_style: str = "chat-completions"
    structured_output: str = "json-object"


PROVIDER_PROFILES: dict[str, ProviderProfile] = {
    "deepseek": ProviderProfile(
        provider_type="deepseek",
        api_key_env="DEEPSEEK_API_KEY",
        model_env="DEEPSEEK_MODEL",
        base_url_env="DEEPSEEK_BASE_URL",
        default_model="deepseek-flash",
        default_base_url="https://api.deepseek.com",
        api_style="responses",
        structured_output="json-schema",
    ),
    "openai": ProviderProfile(
        provider_type="openai",
        api_key_env="OPENAI_API_KEY",
        model_env="OPENAI_MODEL",
        base_url_env="OPENAI_BASE_URL",
        api_style="responses",
        structured_output="json-schema",
    ),
    "dashscope": ProviderProfile(
        provider_type="dashscope",
        api_key_env="DASHSCOPE_API_KEY",
        model_env="DASHSCOPE_MODEL",
        base_url_env="DASHSCOPE_BASE_URL",
        default_model="qwen-plus",
        default_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        api_style="chat-completions",
        structured_output="json-object",
    ),
    "openai-compatible": ProviderProfile(
        provider_type="openai-compatible",
        api_key_env="WORDFORMATTER_AI_API_KEY",
        model_env="WORDFORMATTER_AI_MODEL",
        base_url_env="WORDFORMATTER_AI_BASE_URL",
        api_style="chat-completions",
        structured_output="json-object",
    ),
}

_PROVIDER_ALIASES = {
    "aliyun": "dashscope",
    "ali-cloud": "dashscope",
    "openai_compatible": "openai-compatible",
}

ALLOWED_PROVIDER_CONFIG_KEYS = {
    "api_key_env",
    "api_style",
    "base_url",
    "batch_size",
    "max_response_bytes",
    "max_retries",
    "model",
    "structured_output",
    "thinking_mode",
    "timeout",
    "flash_model",
    "pro_model",
}


def normalize_provider_type(provider_type: str) -> str:
    """Normalize supported service aliases without changing the neutral contract."""

    normalized = str(provider_type or "").strip().lower()
    return _PROVIDER_ALIASES.get(normalized, normalized)


@dataclass(frozen=True)
class OpenAICompatibleSettings:
    """Resolved non-secret settings for an OpenAI-compatible provider."""

    provider_type: str
    model: str
    base_url: str
    api_key_env: str
    api_style: str
    structured_output: str
    thinking_mode: str = "provider_default"
    timeout: float = 60.0
    max_retries: int = 2
    batch_size: int = 100
    max_response_bytes: int = 10 * 1024 * 1024

    @classmethod
    def resolve(
        cls,
        provider_type: str,
        config: Mapping[str, Any] | None = None,
        *,
        environ: Mapping[str, str] | None = None,
    ) -> "OpenAICompatibleSettings":
        """Resolve an alias plus optional non-secret overrides and environment variables."""

        normalized = normalize_provider_type(provider_type)
        profile = PROVIDER_PROFILES.get(normalized)
        if profile is None:
            raise DocumentEngineError(
                f"Unsupported OpenAI-compatible provider: {provider_type}",
                code="AI_PROVIDER_UNAVAILABLE",
                category="provider",
            )
        values = dict(config or {})
        unknown = sorted(set(values) - ALLOWED_PROVIDER_CONFIG_KEYS)
        if unknown:
            raise DocumentEngineError(
                "Provider config contains unsupported settings.",
                code="AI_PROVIDER_CONFIG_INVALID",
                category="provider",
                details={"settings": unknown},
            )
        source = environ if environ is not None else os.environ
        model = str(
            values.get("model")
            or source.get("WORDFORMATTER_AI_MODEL", "")
            or source.get(profile.model_env, "")
            or profile.default_model
        ).strip()
        if not model:
            raise DocumentEngineError(
                f"Model is not configured; set {profile.model_env} or WORDFORMATTER_AI_MODEL.",
                code="AI_PROVIDER_UNAVAILABLE",
                category="provider",
            )
        base_url = str(
            values.get("base_url")
            or source.get("WORDFORMATTER_AI_BASE_URL", "")
            or source.get(profile.base_url_env, "")
            or profile.default_base_url
        ).strip()
        if normalized == "openai-compatible" and not base_url:
            raise DocumentEngineError(
                "Generic OpenAI-compatible provider requires WORDFORMATTER_AI_BASE_URL or base_url.",
                code="AI_PROVIDER_UNAVAILABLE",
                category="provider",
            )
        if base_url:
            _validate_base_url(base_url)
        api_key_env = str(values.get("api_key_env") or profile.api_key_env).strip()
        if not _ENV_NAME_PATTERN.fullmatch(api_key_env):
            raise DocumentEngineError(
                "api_key_env must be an uppercase environment variable name.",
                code="AI_PROVIDER_CONFIG_INVALID",
                category="provider",
            )
        api_style = str(values.get("api_style") or profile.api_style).strip().lower()
        structured_output = str(values.get("structured_output") or profile.structured_output).strip().lower()
        thinking_mode = str(values.get("thinking_mode", "provider_default")).strip().lower()
        if api_style not in {"responses", "chat-completions"}:
            raise DocumentEngineError(
                f"Unsupported api_style: {api_style}",
                code="AI_PROVIDER_CONFIG_INVALID",
                category="provider",
            )
        if structured_output not in {"json-schema", "json-object"}:
            raise DocumentEngineError(
                f"Unsupported structured_output: {structured_output}",
                code="AI_PROVIDER_CONFIG_INVALID",
                category="provider",
            )
        if thinking_mode not in {"provider_default", "enabled", "disabled"}:
            raise DocumentEngineError(
                f"Unsupported thinking_mode: {thinking_mode}",
                code="AI_PROVIDER_CONFIG_INVALID",
                category="provider",
            )
        if api_style == "responses" and thinking_mode != "provider_default":
            raise DocumentEngineError(
                "Explicit thinking_mode is supported only by the chat-completions adapter.",
                code="AI_PROVIDER_CONFIG_INVALID",
                category="provider",
            )
        return cls(
            provider_type=normalized,
            model=model,
            base_url=base_url,
            api_key_env=api_key_env,
            api_style=api_style,
            structured_output=structured_output,
            thinking_mode=thinking_mode,
            timeout=_positive_float(values.get("timeout", 60.0), "timeout"),
            max_retries=_non_negative_int(values.get("max_retries", 2), "max_retries"),
            batch_size=_positive_int(values.get("batch_size", 100), "batch_size"),
            max_response_bytes=_positive_int(values.get("max_response_bytes", 10 * 1024 * 1024), "max_response_bytes"),
        )


class OpenAICompatibleProvider:
    """Translate OpenAI-compatible Responses or Chat APIs into neutral decisions."""

    provider_type = "openai-compatible"

    def __init__(
        self,
        settings: OpenAICompatibleSettings,
        *,
        api_key: str | None = None,
        client: Any | None = None,
        environ: Mapping[str, str] | None = None,
        event_sink: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.settings = settings
        self.provider_type = settings.provider_type
        self.model = settings.model
        self.timeout = settings.timeout
        self.max_retries = settings.max_retries
        self.batch_size = settings.batch_size
        self.max_response_bytes = settings.max_response_bytes
        self.event_sink = event_sink
        self.audit_log: list[dict[str, Any]] = []
        self.last_response_metadata: dict[str, str] = {}
        if client is not None:
            self.client = client
            return
        source = environ if environ is not None else os.environ
        key = (
            api_key or source.get(settings.api_key_env)
            if settings.provider_type == "deepseek"
            else api_key or source.get("WORDFORMATTER_AI_API_KEY") or source.get(settings.api_key_env)
        )
        if not key:
            raise DocumentEngineError(
                f"API key is not configured; set {settings.api_key_env} or WORDFORMATTER_AI_API_KEY.",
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
        client_args: dict[str, Any] = {
            "api_key": key,
            "timeout": settings.timeout,
            "max_retries": settings.max_retries,
        }
        if settings.base_url:
            client_args["base_url"] = settings.base_url
        self.client = OpenAI(**client_args)

    @classmethod
    def from_config(
        cls,
        provider_type: str,
        config: Mapping[str, Any] | None = None,
        *,
        api_key: str | None = None,
        client: Any | None = None,
        environ: Mapping[str, str] | None = None,
        event_sink: Callable[[dict[str, Any]], None] | None = None,
    ) -> "OpenAICompatibleProvider":
        """Build a provider from a service alias and optional non-secret settings."""

        settings = OpenAICompatibleSettings.resolve(provider_type, config, environ=environ)
        return cls(settings, api_key=api_key, client=client, environ=environ, event_sink=event_sink)

    def decide(self, request: StructureDecisionRequest) -> StructureDecisionResponse:
        request.validate()
        decisions: list[StructureDecision] = []
        warnings: list[dict[str, Any]] = []
        batch_total = max(1, (len(request.blocks) + self.batch_size - 1) // self.batch_size)
        for offset in range(0, len(request.blocks), self.batch_size):
            batch = request.blocks[offset : offset + self.batch_size]
            payload = self._request_batch(
                request,
                batch,
                batch_index=offset // self.batch_size + 1,
                batch_total=batch_total,
            )
            decisions.extend(StructureDecision.from_dict(item) for item in payload.get("decisions", []))
            warnings.extend(dict(item) for item in payload.get("warnings", []))
        response = StructureDecisionResponse(
            request_hash=request.request_hash,
            provider=DecisionProviderInfo(
                self.provider_type,
                model=self.model,
                provider_version=(
                    f"openai-compatible-v1:{self.settings.api_style}:"
                    f"thinking-{self.settings.thinking_mode}"
                ),
            ),
            decisions=decisions,
            warnings=warnings,
        )
        response.validate(request)
        return response

    def _request_batch(
        self,
        request: StructureDecisionRequest,
        blocks: list[dict[str, Any]],
        *,
        batch_index: int,
        batch_total: int,
    ) -> dict[str, Any]:
        last_error: Exception | None = None
        base_prompt = build_provider_prompt(request, blocks)
        started = time.perf_counter()
        request_bytes = len(base_prompt.encode("utf-8"))
        self._emit(
            "batch_started",
            "started",
            batch_index=batch_index,
            batch_total=batch_total,
            block_count=len(blocks),
            request_bytes=request_bytes,
            retry_index=0,
        )
        for attempt in range(self.max_retries + 1):
            try:
                correction = _retry_correction(last_error) if attempt else ""
                output_text = self._call_api(base_prompt + correction)
                if len(output_text.encode("utf-8")) > self.max_response_bytes:
                    raise DecisionContractError("Provider response exceeds the configured size limit.")
                payload = json.loads(output_text)
                if not isinstance(payload, dict):
                    raise DecisionContractError("Provider response must be a JSON object.")
                if not isinstance(payload.get("decisions"), list) or not isinstance(payload.get("warnings", []), list):
                    raise DecisionContractError("Provider response must contain decisions and warnings arrays.")
                parsed = [StructureDecision.from_dict(item) for item in payload["decisions"]]
                if any(not isinstance(item, Mapping) for item in payload.get("warnings", [])):
                    raise DecisionContractError("Provider warnings must be an array of objects.")
                _validate_batch_decisions(request, blocks, parsed)
                self._emit(
                    "batch_completed",
                    "success",
                    batch_index=batch_index,
                    batch_total=batch_total,
                    block_count=len(blocks),
                    request_bytes=request_bytes,
                    response_bytes=len(output_text.encode("utf-8")),
                    retry_index=attempt,
                    duration_ms=round((time.perf_counter() - started) * 1000, 3),
                )
                return payload
            except (json.JSONDecodeError, DecisionContractError) as exc:
                last_error = exc
                if attempt < self.max_retries:
                    safe_details = _safe_contract_details(exc)
                    self._emit(
                        "batch_retry",
                        "retrying",
                        batch_index=batch_index,
                        batch_total=batch_total,
                        block_count=len(blocks),
                        request_bytes=request_bytes,
                        retry_index=attempt + 1,
                        error_type=type(exc).__name__,
                        error_code=getattr(exc, "code", None),
                        source_ids=_contract_source_ids(safe_details),
                        contract_details=safe_details or None,
                    )
                    time.sleep(min(0.25 * (2**attempt), 1.0))
            except Exception as exc:  # SDK-specific exceptions stay inside this adapter.
                last_error = exc
                if attempt < self.max_retries:
                    self._emit(
                        "batch_retry",
                        "retrying",
                        batch_index=batch_index,
                        batch_total=batch_total,
                        block_count=len(blocks),
                        request_bytes=request_bytes,
                        retry_index=attempt + 1,
                        error_type=type(exc).__name__,
                    )
                    time.sleep(min(0.25 * (2**attempt), 1.0))
        safe_details = _safe_contract_details(last_error)
        self._emit(
            "batch_failed",
            "failed",
            batch_index=batch_index,
            batch_total=batch_total,
            block_count=len(blocks),
            request_bytes=request_bytes,
            retry_index=self.max_retries,
            duration_ms=round((time.perf_counter() - started) * 1000, 3),
            error_type=type(last_error).__name__ if last_error else "unknown",
            error_code=getattr(last_error, "code", None),
            source_ids=_contract_source_ids(safe_details),
            contract_details=safe_details or None,
        )
        raise DocumentEngineError(
            f"{self.provider_type} decision request failed or returned an invalid response.",
            code="AI_PROVIDER_RESPONSE_INVALID",
            category="provider",
            details={
                "error_type": type(last_error).__name__ if last_error else "unknown",
                "error_code": getattr(last_error, "code", None),
                "contract_details": safe_details,
            },
        ) from last_error

    def _call_api(self, prompt: str) -> str:
        if self.settings.api_style == "responses":
            kwargs: dict[str, Any] = {
                "model": self.model,
                "instructions": _SYSTEM_INSTRUCTIONS,
                "input": prompt,
                "store": False,
                "timeout": self.timeout,
            }
            kwargs["text"] = {
                "format": _response_format()
                if self.settings.structured_output == "json-schema"
                else {"type": "json_object"}
            }
            response = self.client.responses.create(**kwargs)
            output_text = getattr(response, "output_text", None)
        else:
            response_format = (
                {"type": "json_schema", "json_schema": _chat_json_schema()}
                if self.settings.structured_output == "json-schema"
                else {"type": "json_object"}
            )
            kwargs = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": _SYSTEM_INSTRUCTIONS},
                    {"role": "user", "content": prompt},
                ],
                "response_format": response_format,
                "timeout": self.timeout,
            }
            if self.settings.thinking_mode != "provider_default":
                kwargs["extra_body"] = {"thinking": {"type": self.settings.thinking_mode}}
            response = self.client.chat.completions.create(
                **kwargs,
            )
            output_text = _chat_output_text(response)
        self.last_response_metadata = {
            "model": str(getattr(response, "model", self.model) or self.model),
            "system_fingerprint": str(getattr(response, "system_fingerprint", "") or ""),
        }
        if not isinstance(output_text, str) or not output_text.strip():
            raise DecisionContractError("Provider response text is missing.")
        return output_text

    def _emit(self, event: str, status: str, **details: Any) -> None:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "stage": "provider",
            "event": event,
            "status": status,
            "provider": self.provider_type,
            "model": self.model,
            "api_style": self.settings.api_style,
            "thinking_mode": self.settings.thinking_mode,
            **details,
        }
        self.audit_log.append(payload)
        if self.event_sink is not None:
            self.event_sink(dict(payload))


_SYSTEM_INSTRUCTIONS = (
    "You are a deterministic document-structure classifier. Return one valid JSON object only. "
    "The root object must contain decisions and warnings arrays. Every decision must explicitly include "
    "source_id, role, level, confidence, reason_codes, and alternatives. Never return Markdown or hidden reasoning."
)


def _validate_batch_decisions(
    request: StructureDecisionRequest,
    blocks: list[dict[str, Any]],
    decisions: list[StructureDecision],
) -> None:
    """Apply the full neutral response contract to one provider batch before accepting it."""

    source_ids = {str(block.get("source_id", "")) for block in blocks}
    summary = dict(request.document_summary)
    summary["block_count"] = len(blocks)
    batch_request = StructureDecisionRequest(
        document_id=request.document_id,
        document_summary=summary,
        allowed_roles=list(request.allowed_roles),
        blocks=[dict(block) for block in blocks],
        context_windows=[
            dict(item)
            for item in request.context_windows
            if item.get("source_id") in source_ids or item.get("center_source_id") in source_ids
        ],
        rule_evidence=[dict(item) for item in request.rule_evidence if item.get("source_id") in source_ids],
        constraints=dict(request.constraints),
    ).finalize()
    batch_response = StructureDecisionResponse(
        request_hash=batch_request.request_hash,
        provider=DecisionProviderInfo("batch-validation"),
        decisions=decisions,
        warnings=[],
    )
    batch_response.validate(batch_request)


def _retry_correction(error: Exception | None) -> str:
    """Tell JSON-mode models exactly how the previous contract attempt failed."""

    if error is None:
        return ""
    if isinstance(error, json.JSONDecodeError):
        issue = "The previous output was not valid JSON."
    elif isinstance(error, DecisionContractError):
        details = error.details or {}
        missing_fields = details.get("missing_fields")
        if isinstance(missing_fields, list) and missing_fields:
            issue = "The previous decision omitted these required fields: " + ", ".join(str(item) for item in missing_fields) + "."
        else:
            encoded = json.dumps(details, ensure_ascii=False, sort_keys=True)
            issue = error.message
            if encoded != "{}":
                issue += f" Contract details: {encoded[:2000]}."
    else:
        issue = "The previous provider attempt failed before a valid response was accepted."
    return (
        "\nCORRECTION FOR THIS RETRY:\n"
        + issue
        + " Return the complete JSON object again. Every decision must explicitly contain source_id, role, level, "
        "confidence, reason_codes, and alternatives. Use null for non-heading level, [] for no alternatives, "
        "and [] for no warnings. Include exactly one decision for every required input source_id."
    )


def _safe_contract_details(error: Exception | None) -> dict[str, Any]:
    """Keep actionable contract coordinates without persisting provider text."""

    if not isinstance(error, DecisionContractError):
        return {}
    details = error.details or {}
    allowed = {
        "source_id", "role", "level", "allowed_roles", "object_kind",
        "missing_fields", "unknown_source_ids", "missing_source_ids",
        "expected", "actual",
    }
    return {key: details[key] for key in allowed if key in details}


def _contract_source_ids(details: Mapping[str, Any]) -> list[str]:
    source_ids: list[str] = []
    if details.get("source_id"):
        source_ids.append(str(details["source_id"]))
    for key in ("unknown_source_ids", "missing_source_ids"):
        value = details.get(key, [])
        if isinstance(value, list):
            source_ids.extend(str(item) for item in value if str(item))
    return list(dict.fromkeys(source_ids))


def _chat_output_text(response: Any) -> str | None:
    choices = getattr(response, "choices", None)
    if not choices:
        return None
    message = getattr(choices[0], "message", None)
    content = getattr(message, "content", None)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, Mapping) and isinstance(item.get("text"), str):
                parts.append(str(item["text"]))
            elif isinstance(getattr(item, "text", None), str):
                parts.append(str(item.text))
        return "".join(parts) or None
    return None


def _decision_schema() -> dict[str, Any]:
    return {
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
                        "reason_codes": {"type": "array", "items": {"type": "string", "minLength": 1}, "minItems": 1},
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
    }


def _response_format() -> dict[str, Any]:
    return {
        "type": "json_schema",
        "name": "structure_decision_batch",
        "strict": True,
        "schema": _decision_schema(),
    }


def _chat_json_schema() -> dict[str, Any]:
    return {
        "name": "structure_decision_batch",
        "strict": True,
        "schema": _decision_schema(),
    }


def _validate_base_url(base_url: str) -> None:
    parsed = urlsplit(base_url)
    host = (parsed.hostname or "").lower()
    secure = parsed.scheme == "https"
    local_http = parsed.scheme == "http" and host in _LOCAL_HTTP_HOSTS
    if not parsed.netloc or not host or not (secure or local_http):
        raise DocumentEngineError(
            "Provider base_url must use HTTPS; HTTP is allowed only for loopback hosts.",
            code="AI_PROVIDER_CONFIG_INVALID",
            category="provider",
        )
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise DocumentEngineError(
            "Provider base_url must not contain credentials, query parameters, or fragments.",
            code="AI_PROVIDER_CONFIG_INVALID",
            category="provider",
        )


def _positive_float(value: Any, name: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise _numeric_config_error(name, "a number") from exc
    if result <= 0:
        raise _numeric_config_error(name, "greater than zero")
    return result


def _positive_int(value: Any, name: str) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise _numeric_config_error(name, "an integer") from exc
    if result <= 0:
        raise _numeric_config_error(name, "greater than zero")
    return result


def _non_negative_int(value: Any, name: str) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise _numeric_config_error(name, "an integer") from exc
    if result < 0:
        raise _numeric_config_error(name, "zero or greater")
    return result


def _numeric_config_error(name: str, requirement: str) -> DocumentEngineError:
    return DocumentEngineError(
        f"{name} must be {requirement}.",
        code="AI_PROVIDER_CONFIG_INVALID",
        category="provider",
    )
