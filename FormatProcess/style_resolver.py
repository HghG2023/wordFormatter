from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional


DEFAULT_STYLE_ALIASES = {
    "heading_1": ["标题 1", "Heading 1", "GS1"],
    "heading_2": ["标题 2", "Heading 2", "GS2"],
    "heading_3": ["标题 3", "Heading 3", "GS3"],
    "heading_4": ["标题 4", "Heading 4", "GS4"],
    "heading_5": ["标题 5", "Heading 5", "GS5"],
    "heading_6": ["标题 6", "Heading 6", "GS6"],
    "paragraph": ["正文", "Normal", "GS-正文"],
    "list": ["正文", "Normal", "GS-正文"],
    "list_item": ["正文", "Normal", "GS-正文"],
    "figure_caption": ["图题", "题注", "Caption", "GS-图片标题"],
    "table_caption": ["表题", "题注", "Caption", "GS-表格标题"],
    "formula_caption": ["公式", "题注", "Caption"],
    "figure": ["正文", "Normal", "GS-正文"],
    "table": ["正文", "Normal", "GS-正文"],
    "formula": ["正文", "Normal", "GS-正文"],
}


SEMANTIC_BY_ALIAS = {
    "gs1": "heading_1",
    "heading 1": "heading_1",
    "标题 1": "heading_1",
    "标题1": "heading_1",
    "gs2": "heading_2",
    "heading 2": "heading_2",
    "标题 2": "heading_2",
    "标题2": "heading_2",
    "gs3": "heading_3",
    "heading 3": "heading_3",
    "标题 3": "heading_3",
    "标题3": "heading_3",
    "gs4": "heading_4",
    "heading 4": "heading_4",
    "标题 4": "heading_4",
    "标题4": "heading_4",
    "gs5": "heading_5",
    "heading 5": "heading_5",
    "标题 5": "heading_5",
    "标题5": "heading_5",
    "gs6": "heading_6",
    "heading 6": "heading_6",
    "标题 6": "heading_6",
    "标题6": "heading_6",
    "gs-正文": "paragraph",
    "normal": "paragraph",
    "正文": "paragraph",
    "body": "paragraph",
    "paragraph": "paragraph",
    "gs-图片标题": "figure",
    "图题": "figure",
    "图片标题": "figure",
    "figure": "figure",
    "image": "figure",
    "gs-表格标题": "table",
    "表题": "table",
    "表格标题": "table",
    "table": "table",
}


def split_style_candidates(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        values: Iterable[Any] = value
    else:
        values = str(value).replace("，", ",").split(",")
    candidates: List[str] = []
    for item in values:
        text = str(item).strip()
        if text and text not in candidates:
            candidates.append(text)
    return candidates


def normalize_semantic_type(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return "paragraph"
    key = _norm(text)
    if key.startswith("heading_"):
        return key
    if key in SEMANTIC_BY_ALIAS:
        return SEMANTIC_BY_ALIAS[key]
    for candidate in split_style_candidates(text):
        candidate_key = _norm(candidate)
        if candidate_key in SEMANTIC_BY_ALIAS:
            return SEMANTIC_BY_ALIAS[candidate_key]
    return key


def semantic_from_style(style_name: Any, fallback: str = "paragraph") -> str:
    for candidate in split_style_candidates(style_name):
        semantic = SEMANTIC_BY_ALIAS.get(_norm(candidate))
        if semantic:
            return semantic
    return fallback


def style_candidates_for_semantic(
    semantic_type: str,
    template_profile: Optional[Dict[str, Any]] = None,
    fallback_style: Any = None,
) -> List[str]:
    candidates: List[str] = []
    profile_styles = (template_profile or {}).get("styles", {})
    profile_value = profile_styles.get(semantic_type)
    if profile_value is None and semantic_type.startswith("heading_"):
        profile_value = profile_styles.get(f"heading_{semantic_type.rsplit('_', 1)[-1]}")

    for value in (profile_value, fallback_style, DEFAULT_STYLE_ALIASES.get(semantic_type, [])):
        for candidate in split_style_candidates(value):
            if candidate not in candidates:
                candidates.append(candidate)
    return candidates


def first_style_candidate(
    semantic_type: str,
    template_profile: Optional[Dict[str, Any]] = None,
    fallback_style: Any = None,
) -> Optional[str]:
    candidates = style_candidates_for_semantic(semantic_type, template_profile, fallback_style)
    return ",".join(candidates) if candidates else None


def _norm(value: str) -> str:
    return " ".join(value.strip().lower().replace("_", " ").split()).replace("heading ", "heading ")
