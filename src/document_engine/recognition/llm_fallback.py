from __future__ import annotations

import json
from typing import Any, Dict, List

from core.json_utils import load_styles, parse_ai_response
from StructuralAnalysis.AiRecog.AIRecog import get_ai_response


class AIRecognitionError(RuntimeError):
    pass


def classify_with_ai(items: List[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    if not items:
        return {}
    try:
        raw = get_ai_response(items)
        parsed = parse_ai_response(raw)
    except Exception as exc:
        raise AIRecognitionError(f"AI recognition failed: {exc}") from exc

    if isinstance(parsed, dict):
        parsed = [parsed]
    if not isinstance(parsed, list):
        raise AIRecognitionError("AI recognition returned non-list JSON.")

    styles = load_styles()
    results: Dict[int, Dict[str, Any]] = {}
    for entry in parsed:
        if not isinstance(entry, dict) or "index" not in entry or "number" not in entry:
            raise AIRecognitionError(f"AI recognition returned invalid item: {json.dumps(entry, ensure_ascii=False)}")
        idx = int(entry["index"])
        semantic = _semantic_for_number(styles, str(entry["number"]))
        results[idx] = {
            "type": semantic["type"],
            "level": semantic.get("level"),
            "confidence": float(entry.get("confidence", 0.92)),
            "detector": "ai",
            "metadata": {
                **semantic.get("metadata", {}),
                "style_number": str(entry["number"]),
                "style_name": semantic.get("style_name"),
                "reason": entry.get("talk") or entry.get("reason", ""),
            },
        }
    return results


def _semantic_for_number(styles: Dict[str, Any], number: str) -> Dict[str, Any]:
    if number not in styles:
        raise AIRecognitionError(f"AI recognition returned unknown style number: {number}")
    style_name, _, semantic = styles[number]
    semantic = semantic or "paragraph"
    mapping = {
        "heading_1": {"type": "heading", "level": 1},
        "heading_2": {"type": "heading", "level": 2},
        "heading_3": {"type": "heading", "level": 3},
        "heading_4": {"type": "heading", "level": 4},
        "heading_5": {"type": "heading", "level": 5},
        "heading_6": {"type": "heading", "level": 6},
        "paragraph": {"type": "paragraph"},
        "table": {"type": "caption", "metadata": {"caption_type": "table"}},
        "image": {"type": "caption", "metadata": {"caption_type": "figure"}},
        "figure": {"type": "caption", "metadata": {"caption_type": "figure"}},
    }
    result = dict(mapping.get(str(semantic), {"type": "paragraph"}))
    result["style_name"] = style_name
    return result
