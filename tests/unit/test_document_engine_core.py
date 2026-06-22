from pathlib import Path

from document_engine.numbering.engine import NumberingEngine
from document_engine.quality.checker import QualityChecker
from document_engine.raw.schema import RawDocument, RawItem
from document_engine.raw.serializer import load_raw_document, save_raw_document
from document_engine.recognition.recognizer import recognize_document
from document_engine.recognition.rules import classify_text
from document_engine.render_tree.builder import build_render_tree
from document_engine.recognition.llm_fallback import AIRecognitionError
from document_engine.template.loader import load_default_template_bundle, load_template_bundle, load_template_profile, normalize_legacy_styles_json
from document_engine.template.validator import validate_json_profile_data
from document_engine.tree.builder import build_document_tree
from document_engine.tree.validator import validate_document_tree


def test_raw_document_serialization(tmp_path):
    raw = RawDocument(source_path="sample.txt", source_format="txt", items=[RawItem("paragraph:0", "paragraph", text="第一章 绪论")])
    path = tmp_path / "raw_document.json"
    save_raw_document(raw, path)
    loaded = load_raw_document(path)
    assert loaded.items[0].text == "第一章 绪论"
    assert loaded.items[0].source_ref == "paragraph:0"


def test_heading_rule_recognition():
    result = classify_text("1.1.1 研究方法")
    best = result.candidate_types[0]
    assert best.type == "heading"
    assert best.level == 3


def test_caption_rule_recognition():
    result = classify_text("图 1-1 系统架构")
    best = result.candidate_types[0]
    assert best.type == "caption"
    assert best.metadata["caption_type"] == "figure"


def test_document_tree_builder_and_validator():
    raw = RawDocument(
        items=[
            RawItem("paragraph:0", "paragraph", text="1.1 跳级标题"),
            RawItem("paragraph:1", "paragraph", text="正文"),
            RawItem("table:0", "table", content=[["a"]]),
            RawItem("paragraph:2", "paragraph", text="表 1-1 数据"),
        ]
    )
    recognition = recognize_document(raw, recognition_mode="rules")
    tree = build_document_tree(recognition)
    issues = validate_document_tree(tree)
    assert not issues
    headings = [node for node in tree.nodes.values() if node.node_type == "heading"]
    assert headings[0].metadata["level"] == 1
    assert any(entry["code"] == "heading_level_repaired" for entry in tree.audit_log)


def test_numbering_template_render_and_quality():
    raw = RawDocument(
        items=[
            RawItem("paragraph:0", "paragraph", text="第一章 绪论"),
            RawItem("paragraph:1", "paragraph", text="正文"),
            RawItem("paragraph:2", "paragraph", text="图 1-1 架构图"),
        ]
    )
    recognition = recognize_document(raw, recognition_mode="rules")
    tree = build_document_tree(recognition)
    profile = load_template_profile(Path("examples/templates/default_template_profile.json"))
    numbering = NumberingEngine(profile.numbering).number(tree)
    assert any(value["kind"] == "heading" for value in numbering.values())
    render_tree = build_render_tree(tree, profile)
    assert render_tree.nodes["document"].node_type == "document"
    report = QualityChecker().check(tree, render_tree, profile, recognition, {"operations": []})
    assert report["status"] in {"passed", "review_required"}


def test_default_template_bundle_loads_legacy_template_source():
    bundle = load_default_template_bundle()
    assert bundle.source_type == "docx-bundle"
    assert bundle.template_docx is not None
    assert bundle.template_docx.name in {"template.docx", "tamplate.docx"}
    assert bundle.profile.style_for("heading.level_1")
    assert bundle.profile.style_for("caption.figure")


def test_legacy_styles_json_normalization():
    data = {
        "5": ["标题 1,GS1", "一级标题", "heading_1"],
        "1": ["GS-正文", "正文", "paragraph"],
        "9": ["GS-表格标题", "表题", "table"],
        "10": ["GS-图片标题", "图题", "image"],
    }
    normalized = normalize_legacy_styles_json(data)
    assert normalized["heading.level_1"] == "标题 1,GS1,Heading 1"
    assert normalized["paragraph.normal"] == "GS-正文,Normal"
    assert normalized["caption.table"] == "GS-表格标题,Caption"
    assert normalized["caption.figure"] == "GS-图片标题,Caption"


def test_json_profile_validation_reports_missing_field():
    issues = validate_json_profile_data({"name": "bad"})
    assert any(issue["path"] == "version" for issue in issues)


def test_json_profile_loads_single_file():
    bundle = load_template_bundle("examples/templates/default_template_profile.json", template_type="json-profile")
    assert bundle.source_type == "json-profile"
    assert bundle.template_docx is None
    assert bundle.profile.style_for("heading.level_1") == "Heading 1"


def test_ai_rules_uses_ai_candidate(monkeypatch):
    raw = RawDocument(items=[RawItem("paragraph:0", "paragraph", text="系统概述")])

    def fake_ai(items):
        assert items
        return {0: {"type": "heading", "level": 1, "confidence": 0.97, "detector": "ai", "metadata": {"reason": "short title"}}}

    monkeypatch.setattr("document_engine.recognition.recognizer.classify_with_ai", fake_ai)
    recognition = recognize_document(raw, recognition_mode="ai_rules")
    result = recognition["results"][0]
    assert recognition["ai_status"]["status"] == "completed"
    assert result["detector"] == "ai"
    assert result["final_candidate"]["type"] == "heading"


def test_ai_rules_failure_is_raised(monkeypatch):
    raw = RawDocument(items=[RawItem("paragraph:0", "paragraph", text="系统概述")])

    def fail_ai(items):
        raise AIRecognitionError("missing key")

    monkeypatch.setattr("document_engine.recognition.recognizer.classify_with_ai", fail_ai)
    try:
        recognize_document(raw, recognition_mode="ai_rules")
    except AIRecognitionError as exc:
        assert "missing key" in str(exc)
    else:
        raise AssertionError("AIRecognitionError was not raised")
