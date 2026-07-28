from __future__ import annotations


_DEFAULTS = {
    "Han": "zh-CN", "Latin": "en-US", "Digits": "und",
    "Greek": "el-GR", "Cyrillic": "ru-RU", "Hiragana": "ja-JP",
    "Katakana": "ja-JP", "Hangul": "ko-KR", "Arabic": "ar-SA",
    "Hebrew": "he-IL", "Emoji": "zxx", "Common": "und",
    "Inherited": "und", "Unknown": "und",
}


def resolve_language(script: str, *, east_asia: str = "", latin: str = "", bidi: str = "") -> str:
    if script in {"Han", "Hiragana", "Katakana", "Hangul"} and east_asia:
        return east_asia
    if script in {"Latin", "Greek", "Cyrillic"} and latin:
        return latin
    if script in {"Arabic", "Hebrew"} and bidi:
        return bidi
    return _DEFAULTS.get(script, "und")
