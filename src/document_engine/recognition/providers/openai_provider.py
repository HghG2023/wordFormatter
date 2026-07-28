from __future__ import annotations

from typing import Any, Mapping

from .openai_compatible_provider import OpenAICompatibleProvider, OpenAICompatibleSettings


class OpenAIProvider(OpenAICompatibleProvider):
    """Backward-compatible OpenAI Responses API adapter."""

    provider_type = "openai"

    def __init__(
        self,
        *,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 60.0,
        max_retries: int = 2,
        batch_size: int = 100,
        client: Any | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        config: dict[str, Any] = {
            "timeout": timeout,
            "max_retries": max_retries,
            "batch_size": batch_size,
        }
        if model:
            config["model"] = model
        if base_url:
            config["base_url"] = base_url
        settings = OpenAICompatibleSettings.resolve("openai", config, environ=environ)
        super().__init__(settings, api_key=api_key, client=client, environ=environ)
