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


def test_numbered_long_prose_is_not_strong_heading_evidence() -> None:
    text = (
        "1.转子动力学响应分析方面，学者们多从临界转速预测、振动模态分析以及疲劳寿命预测方面入手，"
        "取得较大进展。尤其以参数化建模技术发展迅速，为正文中的技术分析提供依据。"
    )
    report = {
        "document_id": "doc_numbered_prose",
        "blocks": [{
            "source_id": "src_000001",
            "object_kind": "paragraph",
            "text": text,
            "style_features": {},
            "layout_features": {},
            "content_features": {"ends_with_sentence_punctuation": True},
            "relative_position": 0.5,
        }],
    }

    evidence = generate_rule_evidence(report)["evidence"]

    assert not any(item["rule_id"] == "explicit_heading_pattern" for item in evidence)
    body = next(item for item in evidence if item["rule_id"] == "numbered_paragraph_prefix")
    assert body["supports_role"] == "paragraph.normal"
    assert body["details"]["suggested_heading_level"] == 1


def test_short_numbered_title_remains_strong_heading_evidence() -> None:
    report = {
        "document_id": "doc_numbered_heading",
        "blocks": [{
            "source_id": "src_000001",
            "object_kind": "paragraph",
            "text": "1.4 课题主要研究内容与待解决的问题",
            "style_features": {},
            "layout_features": {},
            "content_features": {"ends_with_sentence_punctuation": False},
            "relative_position": 0.5,
        }],
    }

    evidence = generate_rule_evidence(report)["evidence"]

    heading = next(item for item in evidence if item["rule_id"] == "explicit_heading_pattern")
    assert heading["supports_role"] == "heading.level_2"
    assert heading["weight"] == 0.96
