from __future__ import annotations

from dataclasses import dataclass
import unicodedata

try:
    import regex as _regex
except ImportError:  # pragma: no cover - exercised in minimal runtime tests
    _regex = None


@dataclass(frozen=True)
class Grapheme:
    start: int
    end: int
    text: str


def segment_graphemes(text: str) -> list[Grapheme]:
    if _regex is not None:
        return [Grapheme(match.start(), match.end(), match.group(0)) for match in _regex.finditer(r"\X", text)]
    return _fallback(text)


def grapheme_boundaries(text: str) -> frozenset[int]:
    values = {0, len(text)}
    for item in segment_graphemes(text):
        values.add(item.start)
        values.add(item.end)
    return frozenset(values)


def _fallback(text: str) -> list[Grapheme]:
    result: list[Grapheme] = []
    start = 0
    join_next = False
    for index, char in enumerate(text):
        variation = 0xFE00 <= ord(char) <= 0xFE0F
        modifier = 0x1F3FB <= ord(char) <= 0x1F3FF
        combining = bool(unicodedata.combining(char)) or variation or modifier
        if index and not combining and not join_next and char != "\u200d":
            result.append(Grapheme(start, index, text[start:index]))
            start = index
        join_next = char == "\u200d"
    if text:
        result.append(Grapheme(start, len(text), text[start:]))
    return result
