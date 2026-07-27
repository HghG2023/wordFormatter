from pathlib import Path

from document_engine.raw.extractor import extract_raw_document
from document_engine.recognition.decision_orchestrator import build_decision_request
from document_engine.recognition.decision_resolver import resolve_decisions
from document_engine.recognition.feature_builder import build_feature_report
from document_engine.recognition.providers.rule_only import RuleOnlyDecisionProvider
from document_engine.recognition.rule_evidence import generate_rule_evidence


ROOT = Path(__file__).resolve().parents[2]


def _request_and_response():
    raw = extract_raw_document(ROOT / "examples" / "enterprise" / "input.docx")
    features = build_feature_report(raw)
    request = build_decision_request(raw, features, generate_rule_evidence(features))
    return request, RuleOnlyDecisionProvider().decide(request)


def test_resolver_repairs_first_heading_level_and_audits_change() -> None:
    request, response = _request_and_response()
    heading = next(item for item in response.decisions if item.role == "heading.level_1")
    heading.role = "heading.level_3"
    heading.level = 3

    resolved = resolve_decisions(request, response)
    repaired = next(item for item in resolved["decisions"] if item["source_id"] == heading.source_id)

    assert repaired["role"] == "heading.level_1"
    assert repaired["repairs"][0]["repair_code"] == "heading_level_repaired"
    assert any(item.get("status") == "repaired" for item in resolved["audit_log"])


def test_resolver_binds_adjacent_figure_and_table_captions() -> None:
    request, response = _request_and_response()
    resolved = resolve_decisions(request, response)
    captions = [item for item in resolved["decisions"] if item["role"].startswith("caption.")]

    assert len(captions) == 2
    assert all(item["caption_binding"]["status"] == "bound" for item in captions)
    assert {item["caption_binding"]["target_source_id"] for item in captions}


def test_multiple_document_titles_are_reported_for_review() -> None:
    request, response = _request_and_response()
    body = next(item for item in response.decisions if item.role == "paragraph.normal")
    body.role = "document_title"
    body.level = None
    body.confidence = 0.95

    resolved = resolve_decisions(request, response)
    titles = [item for item in resolved["decisions"] if item["role"] == "document_title"]

    assert len(titles) == 2
    assert all("document_title_conflict" in item["review_reasons"] for item in titles)
    assert any(item.get("code") == "TITLE_CONFLICT" for item in resolved["audit_log"])
