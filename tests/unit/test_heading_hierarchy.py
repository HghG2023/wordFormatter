from __future__ import annotations

from document_engine.contracts.decision import (
    DecisionProviderInfo,
    StructureDecision,
    StructureDecisionRequest,
    StructureDecisionResponse,
)
from document_engine.recognition.decision_resolver import resolve_decisions
from document_engine.recognition.heading_hierarchy import (
    analyze_heading_hierarchy,
    review_heading_hierarchy,
)
from document_engine.recognition.providers.callback_provider import CallbackDecisionProvider


_ROLES = ["paragraph.normal", *[f"heading.level_{level}" for level in range(1, 7)]]


def _request_and_response() -> tuple[StructureDecisionRequest, StructureDecisionResponse]:
    blocks = [
        _block("h1", 0, "Overview", bold=1.0),
        _block("h3", 1, "Implementation detail", bold=1.0),
        _block("list", 2, "1）This is a numbered sentence that should remain ordinary body text；", bold=0.0),
    ]
    request = StructureDecisionRequest(
        document_id="heading-fixture",
        document_summary={},
        allowed_roles=list(_ROLES),
        blocks=blocks,
        context_windows=[],
        rule_evidence=[],
        constraints={"heading_level_min": 1, "heading_level_max": 6},
    ).finalize()
    response = StructureDecisionResponse(
        request_hash=request.request_hash,
        provider=DecisionProviderInfo(provider_type="fixture", model="initial"),
        decisions=[
            _decision("h1", 1),
            _decision("h3", 3),
            _decision("list", 1),
        ],
    )
    response.validate(request)
    return request, response


def test_global_heading_analysis_compares_entire_outline() -> None:
    request, response = _request_and_response()

    report = analyze_heading_hierarchy(request, response)

    assert report["heading_count"] == 3
    assert report["level_counts"] == {"1": 2, "3": 1}
    assert {item["code"] for item in report["issues"]} >= {
        "heading_level_jump",
        "heading_list_item_like",
    }
    assert set(report["issue_source_ids"]) == {"h3", "list"}


def test_inconsistent_headings_are_returned_to_ai_with_downgrade_only_roles() -> None:
    request, response = _request_and_response()
    calls = []

    def decide(review_request: StructureDecisionRequest) -> StructureDecisionResponse:
        calls.append(review_request)
        assert review_request.constraints["heading_hierarchy_mode"] == "downgrade_only"
        assert {block["source_id"] for block in review_request.blocks} == {"h3", "list"}
        h3 = next(block for block in review_request.blocks if block["source_id"] == "h3")
        assert "heading.level_1" not in h3["allowed_roles"]
        assert "heading.level_2" not in h3["allowed_roles"]
        return StructureDecisionResponse(
            request_hash=review_request.request_hash,
            provider=DecisionProviderInfo(provider_type="mock-ai", model="hierarchy-review"),
            decisions=[
                StructureDecision(
                    source_id=block["source_id"],
                    role="paragraph.normal",
                    level=None,
                    confidence=0.93,
                    reason_codes=["global_outline_downgrade"],
                    alternatives=[],
                )
                for block in review_request.blocks
            ],
        )

    reviewed, report = review_heading_hierarchy(
        request,
        response,
        provider=CallbackDecisionProvider(decide),
    )

    assert len(calls) == 1
    assert report["ai_review"]["status"] == "completed"
    assert report["final_validation"]["status"] == "passed"
    by_id = {item.source_id: item for item in reviewed.decisions}
    assert by_id["h1"].role == "heading.level_1"
    assert by_id["h3"].role == by_id["list"].role == "paragraph.normal"


def test_rules_only_path_marks_global_issue_without_promoting_heading() -> None:
    request, response = _request_and_response()

    reviewed, report = review_heading_hierarchy(request, response, provider=None)
    resolved = resolve_decisions(request, reviewed)
    h3 = next(item for item in resolved["decisions"] if item["source_id"] == "h3")

    assert report["ai_review"]["status"] == "not_available"
    assert h3["role"] == "heading.level_3"
    assert "heading_hierarchy_inconsistent_after_global_validation" in h3["review_reasons"]


def _block(source_id: str, order: int, text: str, *, bold: float) -> dict:
    return {
        "source_id": source_id,
        "order_index": order,
        "text": text,
        "object_kind": "paragraph",
        "style_features": {
            "style_token": "style-heading",
            "bold_ratio": bold,
            "dominant_font_size_emu": 177800,
        },
        "layout_features": {},
        "content_features": {},
        "allowed_roles": list(_ROLES),
        "heading_level_candidates": [],
        "hard_fact": False,
        "must_decide": True,
        "can_passthrough": False,
    }


def _decision(source_id: str, level: int) -> StructureDecision:
    return StructureDecision(
        source_id=source_id,
        role=f"heading.level_{level}",
        level=level,
        confidence=0.9,
        reason_codes=["fixture_heading"],
        alternatives=[],
    )
