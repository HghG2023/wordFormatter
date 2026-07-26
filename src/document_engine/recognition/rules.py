from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class CandidateType:
    type: str
    confidence: float
    detector: str = "rule"
    level: int | None = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RecognitionResult:
    source_ref: str
    text: str = ""
    raw_type: str = "paragraph"
    candidate_types: List[CandidateType] = field(default_factory=list)
    confidence: float = 0.0
    detector: str = "rule"
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RecognitionResult":
        payload = dict(data)
        payload["candidate_types"] = [CandidateType(**candidate) for candidate in payload.get("candidate_types", [])]
        return cls(**payload)


_HEADING_RULES: list[tuple[re.Pattern[str], int, float]] = [
    (re.compile(r"^\s*#{1}\s+\S+"), 1, 0.98),
    (re.compile(r"^\s*#{2}\s+\S+"), 2, 0.98),
    (re.compile(r"^\s*#{3}\s+\S+"), 3, 0.98),
    (re.compile(r"^\s*第[0-9零一二三四五六七八九十百千万]+[章节部篇]\s*\S*"), 1, 0.96),
    (re.compile(r"^\s*[一二三四五六七八九十百千万]+、\s*\S+"), 1, 0.93),
    (re.compile(r"^\s*\d+[、.]\s+\S+"), 1, 0.90),
    (re.compile(r"^\s*\d+\.\d+(?!\.)\s*\S*"), 2, 0.94),
    (re.compile(r"^\s*\d+\.\d+\.\d+(?!\.)\s*\S*"), 3, 0.95),
    (re.compile(r"^\s*（[一二三四五六七八九十]+）\s*\S+"), 2, 0.90),
    (re.compile(r"^\s*\d+[）)]\s*\S+"), 3, 0.82),
]

_FIGURE = re.compile(r"^\s*(图\s*\d+(?:[-.．]\d+)*|Figure\s+\d+(?:[-.]\d+)*|Fig\.?\s*\d+(?:[-.]\d+)*)", re.IGNORECASE)
_TABLE = re.compile(r"^\s*(表\s*\d+(?:[-.．]\d+)*|Table\s+\d+(?:[-.]\d+)*)", re.IGNORECASE)
_FORMULA = re.compile(r"^\s*[（(]\s*\d+(?:[-.]\d+)+\s*[）)]\s*$")
_SPECIAL = {
    "目录": "toc",
    "参考文献": "references",
    "附录": "appendix",
    "致谢": "acknowledgement",
    "摘要": "abstract",
}


def classify_text(text: str, raw_type: str = "paragraph") -> RecognitionResult:
    stripped = (text or "").strip()
    candidates: List[CandidateType] = []
    if raw_type == "table":
        candidates.append(CandidateType("table", 0.99))
    elif raw_type == "image":
        candidates.append(CandidateType("figure", 0.90, metadata={"from_raw_type": True}))
    elif _TABLE.match(stripped):
        candidates.append(CandidateType("caption", 0.98, metadata={"caption_type": "table"}))
    elif _FIGURE.match(stripped):
        candidates.append(CandidateType("caption", 0.98, metadata={"caption_type": "figure"}))
    elif _FORMULA.match(stripped):
        candidates.append(CandidateType("caption", 0.92, metadata={"caption_type": "formula"}))
    else:
        for label, node_type in _SPECIAL.items():
            if stripped.startswith(label):
                candidates.append(CandidateType(node_type, 0.94))
                break
        if not candidates:
            for pattern, level, confidence in sorted(_HEADING_RULES, key=lambda row: -row[1]):
                if pattern.match(stripped):
                    candidates.append(CandidateType("heading", confidence, level=level))
                    break

    if not candidates:
        confidence = 0.85 if len(stripped) > 0 else 0.55
        candidates.append(CandidateType("paragraph", confidence))

    best = max(candidates, key=lambda candidate: candidate.confidence)
    return RecognitionResult(
        source_ref="",
        text=text,
        raw_type=raw_type,
        candidate_types=candidates,
        confidence=best.confidence,
        detector=best.detector,
        metadata={},
    )

