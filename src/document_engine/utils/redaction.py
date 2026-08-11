from __future__ import annotations

import os
import re
from typing import Any


_AUTHORIZATION = re.compile(r"(?i)(authorization\s*[:=]\s*(?:bearer\s+)?)[^\s'\"]+")
_QUERY_SECRET = re.compile(r"(?i)([?&](?:api[_-]?key|token|secret|signature)=)[^&#\s]+")


def redact_text(value: str) -> str:
    result = _AUTHORIZATION.sub(r"\1<redacted>", str(value))
    result = _QUERY_SECRET.sub(r"\1<redacted>", result)
    for key, secret in os.environ.items():
        if secret and len(secret) >= 8 and any(token in key.upper() for token in ("KEY", "TOKEN", "SECRET", "PASSWORD")):
            result = result.replace(secret, "<redacted>")
    return result


def redact_payload(value: Any, *, key: str = "") -> Any:
    if any(token in key.casefold() for token in ("api_key", "authorization", "secret", "password", "token")):
        return "<redacted>" if value not in {None, ""} else value
    if isinstance(value, dict):
        return {str(item_key): redact_payload(item, key=str(item_key)) for item_key, item in value.items()}
    if isinstance(value, list):
        return [redact_payload(item) for item in value]
    if isinstance(value, tuple):
        return [redact_payload(item) for item in value]
    return redact_text(value) if isinstance(value, str) else value
