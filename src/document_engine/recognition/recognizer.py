from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List

from document_engine.raw.schema import RawDocument, RawItem
from document_engine.utils.json_io import to_json_file

from .rules import RecognitionResult, classify_text
from .llm_fallback import AIRecognitionError, classify_with_ai


def recognize_document(raw_document: RawDocument, recognition_mode: str = "ai_rules") -> Dict[str, object]:
    results: List[RecognitionResult] = []
    review_list = []
    ai_items: List[Dict[str, Any]] = []
    for item in raw_document.items:
        result = classify_text(item.text, item.raw_type)
        result.source_ref = item.source_ref
        result.metadata.update({"position": item.position, "style": item.style, **item.metadata})
        results.append(result)
        if recognition_mode == "ai_rules" and _needs_ai_review(item, result):
            ai_items.append(_ai_item(item, len(results) - 1, result))
        if result.confidence < 0.7:
            review_list.append({"source_ref": item.source_ref, "confidence": result.confidence, "reason": "low_confidence"})

    ai_status: Dict[str, Any] = {"mode": recognition_mode, "status": "not_used", "reviewed_count": 0}
    ai_candidates: Dict[int, Dict[str, Any]] = {}
    if recognition_mode == "ai_rules":
        try:
            ai_candidates = classify_with_ai(ai_items)
            ai_status = {"mode": recognition_mode, "status": "completed", "reviewed_count": len(ai_items)}
        except AIRecognitionError as exc:
            ai_status = {"mode": recognition_mode, "status": "failed", "reviewed_count": len(ai_items), "error": str(exc)}
            raise
    elif recognition_mode != "rules":
        raise ValueError(f"Unsupported recognition mode: {recognition_mode}")

    output_results = []
    for index, result in enumerate(results):
        result_dict = asdict(result)
        rule_candidates = result_dict.get("candidate_types", [])
        ai_candidate = ai_candidates.get(index)
        final_candidate = ai_candidate or _best_candidate(rule_candidates)
        if ai_candidate:
            result_dict["candidate_types"] = [ai_candidate] + rule_candidates
            result_dict["confidence"] = ai_candidate["confidence"]
            result_dict["detector"] = "ai"
        result_dict["rule_candidates"] = rule_candidates
        result_dict["ai_candidate"] = ai_candidate
        result_dict["final_candidate"] = final_candidate
        result_dict["reason"] = (final_candidate or {}).get("metadata", {}).get("reason", "")
        output_results.append(result_dict)

    return {
        "version": "recognition-v1",
        "source_path": raw_document.source_path,
        "recognition_mode": recognition_mode,
        "ai_status": ai_status,
        "results": output_results,
        "review_list": review_list,
        "audit_log": list(raw_document.audit_log),
    }


def save_recognition(recognition: Dict[str, object], path: str | Path) -> Path:
    return to_json_file(recognition, path)


def _needs_ai_review(item: RawItem, result: RecognitionResult) -> bool:
    text = (item.text or "").strip()
    if not text or item.raw_type != "paragraph":
        return False
    best = max(result.candidate_types, key=lambda candidate: candidate.confidence)
    if result.confidence < 0.7:
        return True
    if best.type in {"heading", "caption"}:
        return True
    if len(text) <= 40 and not text.endswith(("。", ".", "；", ";", "！", "?", "？")):
        return True
    return False


def _ai_item(item: RawItem, index: int, result: RecognitionResult) -> Dict[str, Any]:
    style = item.style or {}
    metadata = item.metadata or {}
    return {
        "index": index,
        "source_ref": item.source_ref,
        "text": item.text,
        "font_name": style.get("font_name") or style.get("name"),
        "font_size": style.get("font_size"),
        "bold": style.get("bold"),
        "alignment": style.get("alignment"),
        "left_indent": style.get("left_indent"),
        "first_line_indent": style.get("first_line_indent"),
        "space_before": style.get("space_before"),
        "space_after": style.get("space_after"),
        "has_image": metadata.get("has_image"),
        "has_math": metadata.get("has_math"),
        "in_table": item.raw_type == "table",
        "rule_matched_style": _best_candidate([candidate.to_dict() for candidate in result.candidate_types]).get("type"),
    }


def _best_candidate(candidates: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not candidates:
        return {"type": "paragraph", "confidence": 0.5, "detector": "rule", "metadata": {}}
    return max(candidates, key=lambda candidate: candidate.get("confidence", 0))
