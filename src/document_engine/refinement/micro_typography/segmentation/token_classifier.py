from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Token:
    start: int
    end: int
    kind: str
    value: str
    protected: bool = False


_PATTERNS: tuple[tuple[str, re.Pattern[str], bool], ...] = (
    ("url", re.compile(r"(?i)\b(?:https?|ftp)://[^\s<>{}\[\]]+"), True),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), True),
    ("windows_path", re.compile(r"(?<!\w)[A-Za-z]:\\(?:[^\\\r\n<>:\"|?*]+\\)+[^\\\r\n<>:\"|?*]*?(?=\s+(?:\d|https?://)|$|[;,，。；])", re.I), True),
    ("windows_path", re.compile(r"(?<!\w)[A-Za-z]:\\(?:[^\\\s\r\n<>:\"|?*]+\\)*[^\\\s\r\n<>:\"|?*]+"), True),
    ("unix_path", re.compile(r"(?<!\w)/(?:[A-Za-z0-9._~-]+/)+[A-Za-z0-9._~-]*"), True),
    ("doi", re.compile(r"(?i)\b10\.\d{4,9}/[-._;()/:A-Z0-9]+\b"), True),
    ("standard_number", re.compile(r"\b(?:GB/?T|GJB|ISO|IEC|IEEE|ASTM)\s*[-A-Z]*\s*\d+(?:[-.:]\d+)*\b", re.I), True),
    ("version", re.compile(r"\bv?\d+(?:\.\d+){1,5}(?:[-+][A-Za-z0-9.-]+)?\b", re.I), True),
    ("model_identifier", re.compile(r"\b(?=[A-Z0-9-]{4,}\b)(?=[A-Z0-9-]*[A-Z])(?=[A-Z0-9-]*\d)[A-Z0-9]+(?:-[A-Z0-9]+)+\b"), True),
    ("scientific_number", re.compile(r"(?<!\w)[+-]?(?:\d+(?:\.\d+)?|\.\d+)[eE][+-]?\d+(?!\w)"), True),
    ("number_unit", re.compile(r"(?<!\w)\d+(?:\.\d+)?(?:[\u00a0\u202f ]+)(?:kg|g|mg|km|m|cm|mm|μm|nm|s|ms|Hz|kHz|MHz|GHz|V|mV|A|mA|W|kW|°C|%)(?!\w)"), True),
    ("technical_symbol", re.compile(r"[±×÷≤≥≈≠∞∑∏√∫µμΩ℃°‰]"), True),
    ("date_time", re.compile(r"\b\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?\b"), True),
    ("number", re.compile(r"(?<!\w)\d+(?:[.,]\d+)*(?:%|‰)?(?!\w)"), False),
    ("latin_word", re.compile(r"\b[A-Za-z]+(?:['’-][A-Za-z]+)*\b"), False),
)


def classify_tokens(text: str) -> list[Token]:
    claimed = [False] * len(text)
    result: list[Token] = []
    for kind, pattern, protected in _PATTERNS:
        for match in pattern.finditer(text):
            if any(claimed[match.start():match.end()]):
                continue
            for index in range(match.start(), match.end()):
                claimed[index] = True
            result.append(Token(match.start(), match.end(), kind, match.group(0), protected))
    return sorted(result, key=lambda item: (item.start, item.end, item.kind))


def token_at(tokens: list[Token], start: int, end: int) -> Token | None:
    return next((token for token in tokens if token.start <= start and token.end >= end), None)
