import os
from pathlib import Path
from typing import Optional

import yaml
from openai import OpenAI

from .massagecreator import build_system_prompt


# Cache key: (config_path, provider), value=(provider_config, client)
_cache = {}
CONFIG_PATH = "StructuralAnalysis/AiRecog/config_ai.yaml"
ENV_SENTINEL = "see-env"
ENV_KEY_MAP = {
    "aliyun": ("aliyun-apikey", "ALIYUN_API_KEY"),
    "deepseek": ("deepseek-apikey", "DEEPSEEK_API_KEY"),
    "yinhe": ("yinhe-apikey", "YINHE_API_KEY"),
}

MODEL = "aliyun"


def _project_root() -> Path:
    candidate = Path.cwd()
    for path in (candidate, *candidate.parents):
        if (path / "main.py").exists():
            return path
    return Path(__file__).resolve().parents[2]


def _load_dotenv(env_path: Optional[Path] = None) -> dict:
    env_path = env_path or (_project_root() / ".env")
    values = {}
    if not env_path.exists():
        return values

    with open(env_path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue

            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key:
                values[key] = value
    return values


def _resolve_api_key(provider_config: dict, provider: str) -> str:
    configured_key = provider_config.get("apikey")
    if configured_key != ENV_SENTINEL:
        return configured_key

    dotenv_values = _load_dotenv()
    for env_key in ENV_KEY_MAP.get(provider, ()):
        value = os.getenv(env_key) or dotenv_values.get(env_key)
        if value:
            return value

    expected_keys = ", ".join(ENV_KEY_MAP.get(provider, ()))
    raise ValueError(f"Missing API key for '{provider}'. Expected one of: {expected_keys}")


def _load_provider_config(config_path: str, provider: str) -> dict:
    with open(config_path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}

    if provider not in config:
        raise KeyError(f"Missing provider config: {provider}")
    return config[provider]


def _get_client(config_path: str, model: str = "deepseek"):
    """Get the configured provider and OpenAI-compatible client."""
    cache_key = (str(Path(config_path).resolve()), model)
    if cache_key in _cache:
        return _cache[cache_key]

    aimanger = _load_provider_config(config_path, model)
    api_key = _resolve_api_key(aimanger, model)
    client = OpenAI(
        api_key=api_key,
        base_url=aimanger.get("baseurl"),
    )
    _cache[cache_key] = (aimanger, client)
    return aimanger, client


def ask_ai(user_message: str, model=MODEL):
    system_prompt = build_system_prompt()
    if model == "deepseek":
        return ask_ai_deepseek(user_message, system_prompt)
    elif model == "aliyun":
        return ask_ai_aliyun(user_message, system_prompt)
    elif model == "yinhe":
        return ask_ai_yinhe(user_message, system_prompt)
    raise ValueError(f"Unsupported AI model provider: {model}")


def ask_ai_yinhe(user_message: str, system_prompt: str, config_path: str = CONFIG_PATH) -> str:
    try:
        aimanger, client = _get_client(config_path, model="yinhe")

        completion = client.chat.completions.create(
            model=aimanger.get("model")[-1],
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message}
            ]
        )
        return completion.choices[0].message.content
    except Exception as e:
        return f"错误信息：{e}\n 请参考文档：https://help.aliyun.com/model-studio/developer-reference/error-code"


def ask_ai_aliyun(user_message: str, system_prompt: str, config_path: str = CONFIG_PATH) -> str:
    try:
        aimanger, client = _get_client(config_path, model="aliyun")

        completion = client.chat.completions.create(
            model=aimanger.get("model")[-1],
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message}
            ]
        )
        return completion.choices[0].message.content
    except Exception as e:
        return f"错误信息：{e}\n 请参考文档：https://help.aliyun.com/model-studio/developer-reference/error-code"


def ask_ai_deepseek(user_message: str, system_prompt: str, config_path: str = CONFIG_PATH) -> str:
    try:
        aimanger, client = _get_client(config_path, model="deepseek")

        response = client.chat.completions.create(
            model=aimanger.get("model")[0],
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            stream=False,
            extra_body={"thinking": {"type": aimanger.get("thinking")}},
            response_format={
                "type": "json_object"
            }
        )
        return response.choices[0].message.content
    except Exception as e:
        return f"错误信息：{e}\n 请参考文档：https://help.aliyun.com/model-studio/developer-reference/error-code"


if __name__ == "__main__":
    pass
