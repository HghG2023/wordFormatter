from __future__ import annotations

import re
from collections import Counter, defaultdict
from statistics import median
from typing import Any, Dict

from document_engine.contracts.decision import (
    StructureDecision,
    StructureDecisionRequest,
    StructureDecisionResponse,
)

from .providers.base import StructureDecisionProvider
from .rule_evidence import explicit_heading_level


REPORT_SCHEMA_VERSION = "heading-hierarchy-report-v1"
_HEADING_PREFIX = "heading.level_"
_LIST_ITEM_PREFIX = re.compile(r"^\s*(?:[（(]?\d{1,3}[）)]|[A-Za-z][）)])")
_SENTENCE_ENDINGS = "。；;！？!?"


def analyze_heading_hierarchy(
    request: StructureDecisionRequest,
    response: StructureDecisionResponse,
) -> Dict[str, Any]:
    """Compare the complete heading outline and report structural outliers."""

    request.validate()
    response.validate(request)
    blocks = {str(block["source_id"]): block for block in request.blocks}
    decisions = sorted(response.decisions, key=lambda item: int(blocks[item.source_id]["order_index"]))
    outline: list[Dict[str, Any]] = []
    issues: list[Dict[str, Any]] = []
    seen_issue_keys: set[tuple[str, str]] = set()
    active_levels: list[int] = []

    for decision in decisions:
        if not decision.role.startswith(_HEADING_PREFIX):
            continue
        block = blocks[decision.source_id]
        level = int(decision.level or decision.role.rsplit("_", 1)[-1])
        text = str(block.get("text", ""))
        style = dict(block.get("style_features") or {})
        item = {
            "source_id": decision.source_id,
            "order_index": int(block.get("order_index", 0)),
            "text": text[:160],
            "role": decision.role,
            "level": level,
            "confidence": decision.confidence,
            "style_token": style.get("style_token"),
            "bold_ratio": _float_or_none(style.get("bold_ratio")),
            "font_size_emu": _float_or_none(style.get("dominant_font_size_emu")),
        }
        outline.append(item)

        if not active_levels and level > 1:
            _add_issue(issues, seen_issue_keys, item, "heading_initial_level_gap", "The first recognized heading starts below level 1.")
        elif active_levels and level > active_levels[-1] + 1:
            _add_issue(
                issues,
                seen_issue_keys,
                item,
                "heading_level_jump",
                f"Heading level {level} jumps beyond the active level {active_levels[-1]}.",
            )

        encoded = explicit_heading_level(text)
        if encoded is not None and encoded != level:
            _add_issue(
                issues,
                seen_issue_keys,
                item,
                "heading_numbering_level_mismatch",
                f"Visible numbering suggests level {encoded}, but recognition selected level {level}.",
            )
        if _looks_like_numbered_list_item(text):
            _add_issue(
                issues,
                seen_issue_keys,
                item,
                "heading_list_item_like",
                "The candidate resembles a numbered sentence/list item rather than a standalone heading.",
            )

        while active_levels and active_levels[-1] >= level:
            active_levels.pop()
        active_levels.append(level)

    _add_format_outliers(outline, issues, seen_issue_keys)
    _add_style_level_conflicts(outline, issues, seen_issue_keys)
    issue_source_ids = sorted({str(issue["source_id"]) for issue in issues})
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "status": "review_required" if issues else "passed",
        "heading_count": len(outline),
        "level_counts": {str(level): count for level, count in sorted(Counter(item["level"] for item in outline).items())},
        "issue_count": len(issues),
        "issue_source_ids": issue_source_ids,
        "outline": outline,
        "issues": issues,
    }


def review_heading_hierarchy(
    request: StructureDecisionRequest,
    response: StructureDecisionResponse,
    *,
    provider: StructureDecisionProvider | None,
) -> tuple[StructureDecisionResponse, Dict[str, Any]]:
    """Return inconsistent headings to an AI provider under downgrade-only constraints."""

    initial = analyze_heading_hierarchy(request, response)
    if not initial["issues"]:
        return response, {**initial, "initial_validation": initial, "ai_review": {"status": "not_needed"}}
    if provider is None:
        annotate_unresolved_heading_issues(response, initial)
        return response, {
            **initial,
            "initial_validation": initial,
            "ai_review": {"status": "not_available", "reason": "The selected recognition mode has no AI provider."},
        }

    review_request = _build_downgrade_request(request, response, initial)
    reviewed = provider.decide(review_request)
    reviewed.validate(review_request)
    replacements = {item.source_id: item for item in reviewed.decisions}
    merged_decisions: list[StructureDecision] = []
    applied: list[Dict[str, Any]] = []
    for original in response.decisions:
        replacement = replacements.get(original.source_id)
        if replacement is None:
            merged_decisions.append(original)
            continue
        replacement.reason_codes = list(dict.fromkeys([*replacement.reason_codes, "heading_hierarchy_ai_downgrade_review"]))
        merged_decisions.append(replacement)
        applied.append(
            {
                "source_id": original.source_id,
                "from_role": original.role,
                "to_role": replacement.role,
                "from_level": original.level,
                "to_level": replacement.level,
                "confidence": replacement.confidence,
            }
        )
    merged = StructureDecisionResponse(
        request_hash=request.request_hash,
        provider=response.provider,
        decisions=merged_decisions,
        warnings=[
            *response.warnings,
            *reviewed.warnings,
            {
                "code": "heading_hierarchy_ai_downgrade_review",
                "candidate_count": len(replacements),
                "changed_count": sum(1 for item in applied if item["from_role"] != item["to_role"]),
            },
        ],
    )
    merged.validate(request)
    final = analyze_heading_hierarchy(request, merged)
    annotate_unresolved_heading_issues(merged, final)
    return merged, {
        **final,
        "initial_validation": initial,
        "final_validation": final,
        "ai_review": {
            "status": "completed",
            "provider_type": reviewed.provider.provider_type,
            "model": reviewed.provider.model,
            "request_hash": review_request.request_hash,
            "candidate_count": len(replacements),
            "applied": applied,
        },
    }


def annotate_unresolved_heading_issues(response: StructureDecisionResponse, report: Dict[str, Any]) -> None:
    unresolved = set(report.get("issue_source_ids", []))
    for decision in response.decisions:
        if decision.source_id in unresolved and "heading_hierarchy_review_required" not in decision.reason_codes:
            decision.reason_codes.append("heading_hierarchy_review_required")


def _build_downgrade_request(
    request: StructureDecisionRequest,
    response: StructureDecisionResponse,
    report: Dict[str, Any],
) -> StructureDecisionRequest:
    candidates = set(report["issue_source_ids"])
    decision_by_id = {item.source_id: item for item in response.decisions}
    blocks: list[Dict[str, Any]] = []
    allowed_union: set[str] = set()
    for original_block in request.blocks:
        source_id = str(original_block["source_id"])
        if source_id not in candidates:
            continue
        current = decision_by_id[source_id]
        current_level = int(current.level or current.role.rsplit("_", 1)[-1])
        original_allowed = set(original_block.get("allowed_roles", request.allowed_roles))
        downgrade_roles = [
            role
            for role in ["paragraph.normal", *[f"heading.level_{level}" for level in range(current_level, 7)]]
            if role in original_allowed
        ]
        block = dict(original_block)
        block["allowed_roles"] = downgrade_roles
        block["must_decide"] = True
        block["current_role"] = current.role
        block["current_level"] = current_level
        block["hierarchy_issues"] = [
            issue for issue in report["issues"] if issue["source_id"] == source_id
        ]
        blocks.append(block)
        allowed_union.update(downgrade_roles)

    outline = [
        {
            "source_id": item["source_id"],
            "order_index": item["order_index"],
            "text": item["text"],
            "role": item["role"],
            "level": item["level"],
            "style_token": item["style_token"],
            "bold_ratio": item["bold_ratio"],
            "font_size_emu": item["font_size_emu"],
        }
        for item in report["outline"]
    ]
    return StructureDecisionRequest(
        document_id=request.document_id,
        document_summary={
            **request.document_summary,
            "heading_hierarchy_review": {
                "mode": "downgrade_only",
                "all_heading_outline": outline,
                "issue_count": report["issue_count"],
            },
        },
        allowed_roles=sorted(allowed_union),
        blocks=blocks,
        context_windows=[
            dict(item) for item in request.context_windows if str(item.get("source_id")) in candidates
        ],
        rule_evidence=[
            dict(item) for item in request.rule_evidence if str(item.get("source_id")) in candidates
        ],
        constraints={
            **request.constraints,
            "heading_hierarchy_mode": "downgrade_only",
            "heading_hierarchy_instruction": (
                "Compare every candidate with the complete heading outline. Keep it at the current level, "
                "move it only to a numerically deeper level, or downgrade it to paragraph.normal. Never promote it."
            ),
        },
    ).finalize()


def _add_format_outliers(
    outline: list[Dict[str, Any]],
    issues: list[Dict[str, Any]],
    seen: set[tuple[str, str]],
) -> None:
    by_level: dict[int, list[Dict[str, Any]]] = defaultdict(list)
    for item in outline:
        by_level[int(item["level"])].append(item)
    for level, items in by_level.items():
        if len(items) < 4:
            continue
        bold_values = [item["bold_ratio"] for item in items if item["bold_ratio"] is not None]
        size_values = [item["font_size_emu"] for item in items if item["font_size_emu"] is not None]
        median_bold = median(bold_values) if bold_values else None
        median_size = median(size_values) if size_values else None
        for item in items:
            bold_outlier = (
                median_bold is not None
                and item["bold_ratio"] is not None
                and abs(float(item["bold_ratio"]) - float(median_bold)) >= 0.70
            )
            size_outlier = (
                median_size not in {None, 0}
                and item["font_size_emu"] is not None
                and abs(float(item["font_size_emu"]) - float(median_size)) / float(median_size) >= 0.25
            )
            if bold_outlier or size_outlier:
                _add_issue(
                    issues,
                    seen,
                    item,
                    "heading_format_outlier",
                    f"Formatting differs materially from the document-wide level-{level} heading pattern.",
                )


def _add_style_level_conflicts(
    outline: list[Dict[str, Any]],
    issues: list[Dict[str, Any]],
    seen: set[tuple[str, str]],
) -> None:
    by_style: dict[str, list[Dict[str, Any]]] = defaultdict(list)
    for item in outline:
        if item.get("style_token"):
            by_style[str(item["style_token"])].append(item)
    for style_token, items in by_style.items():
        if len(items) < 4:
            continue
        counts = Counter(int(item["level"]) for item in items)
        dominant_level, dominant_count = counts.most_common(1)[0]
        if len(counts) == 1 or dominant_count / len(items) < 0.70:
            continue
        for item in items:
            if int(item["level"]) != dominant_level:
                _add_issue(
                    issues,
                    seen,
                    item,
                    "heading_style_level_conflict",
                    f"Style token {style_token} is predominantly used at level {dominant_level}.",
                )


def _looks_like_numbered_list_item(text: str) -> bool:
    value = text.strip()
    return bool(
        _LIST_ITEM_PREFIX.match(value)
        and (len(value) > 32 or any(value.endswith(mark) for mark in _SENTENCE_ENDINGS))
    )


def _add_issue(
    issues: list[Dict[str, Any]],
    seen: set[tuple[str, str]],
    item: Dict[str, Any],
    code: str,
    message: str,
) -> None:
    key = (str(item["source_id"]), code)
    if key in seen:
        return
    seen.add(key)
    issues.append(
        {
            "code": code,
            "source_id": item["source_id"],
            "order_index": item["order_index"],
            "current_role": item["role"],
            "current_level": item["level"],
            "message": message,
        }
    )


def _float_or_none(value: Any) -> float | None:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None
