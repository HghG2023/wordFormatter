from __future__ import annotations

import unicodedata


def script_of(cluster: str) -> str:
    if not cluster:
        return "Unknown"
    code = ord(cluster[0])
    if cluster[0].isdigit():
        return "Digits"
    if 0x1F000 <= code <= 0x1FAFF or 0x2600 <= code <= 0x27BF:
        return "Emoji"
    if 0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF or 0xF900 <= code <= 0xFAFF:
        return "Han"
    if 0x3040 <= code <= 0x309F:
        return "Hiragana"
    if 0x30A0 <= code <= 0x30FF:
        return "Katakana"
    if 0xAC00 <= code <= 0xD7AF or 0x1100 <= code <= 0x11FF:
        return "Hangul"
    if 0x0370 <= code <= 0x03FF:
        return "Greek"
    if 0x0400 <= code <= 0x052F:
        return "Cyrillic"
    if 0x0590 <= code <= 0x05FF:
        return "Hebrew"
    if 0x0600 <= code <= 0x08FF:
        return "Arabic"
    name = unicodedata.name(cluster[0], "")
    if "LATIN" in name:
        return "Latin"
    category = unicodedata.category(cluster[0])
    if category.startswith(("P", "S", "Z", "M")):
        return "Common" if not category.startswith("M") else "Inherited"
    return "Unknown"
