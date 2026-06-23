from __future__ import annotations

from typing import Any, Dict, List


class AIRecognitionError(RuntimeError):
    pass


def classify_with_ai(items: List[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    if not items:
        return {}
    raise AIRecognitionError(
        "AI recognition backend is not configured in the mainline package. "
        "Use recognition_mode='rules' or register a src/document_engine AI provider."
    )
