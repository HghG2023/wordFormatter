from __future__ import annotations

import json
import random
from pathlib import Path

import pytest
from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from lxml import etree

from document_engine.refinement.micro_typography.analyzer import MicroTypographyAnalyzer
from document_engine.refinement.micro_typography.configuration import resolve_micro_typography_config
from document_engine.refinement.micro_typography.hashing import business_content_hash, exact_visible_text_hash
from document_engine.refinement.micro_typography.policy_resolver import TextPolicyResolver
from document_engine.refinement.micro_typography.planner import MicroTypographyPlanner
from document_engine.refinement.micro_typography.profiles.defaults import default_micro_typography_config
from document_engine.refinement.micro_typography.profiles.registry import ProfileRegistry
from document_engine.refinement.micro_typography.segmentation.grapheme_segmenter import grapheme_boundaries, segment_graphemes
from document_engine.refinement.micro_typography.segmentation.script_segmenter import script_of
from document_engine.refinement.micro_typography.segmentation.token_classifier import classify_tokens
from document_engine.refinement.micro_typography.service import MicroTypographyService
from document_engine.refinement.micro_typography.contracts import ContextPath, LanguageSpan
from document_engine.refinement.contracts import RefinementIntent, TextSpan
from document_engine.renderer.operation_registry import default_operation_registry
from document_engine.cli.main import _config_from_args, build_parser


def _config(*, cleanup: bool = False, blanks: bool = False) -> dict:
    value = default_micro_typography_config()
    value["enabled"] = True
    value["table_defaults"]["enabled"] = False
    value["language_profiles"] = {
        "zh_hans": {
            "scripts": ["Han"],
            "fonts": {"eastAsia": "宋体"},
            "lang": {"eastAsia": "zh-CN"},
        },
        "latin_default": {
            "scripts": ["Latin", "Greek", "Cyrillic"],
            "fonts": {"ascii": "Times New Roman", "hAnsi": "Times New Roman"},
            "lang": {"val": "en-US"},
        },
    }
    value["location_profiles"] = {
        "table_body": {"container": "table_cell", "roles": ["table.body"], "preserve_manual_emphasis": True},
    }
    value["cleanup"]["spaces"]["enabled"] = cleanup
    value["cleanup"]["tabs"]["enabled"] = cleanup
    value["cleanup"]["blank_paragraphs"]["enabled"] = blanks
    return value


def test_grapheme_boundaries_keep_combining_emoji_and_variation_sequences() -> None:
    text = "A\u0301👩‍🚀中️"
    values = segment_graphemes(text)
    assert [item.text for item in values] == ["A\u0301", "👩‍🚀", "中️"]
    assert grapheme_boundaries(text) == frozenset({0, 2, 5, 7})


@pytest.mark.parametrize(
    ("value", "expected"),
    [("中", "Han"), ("A", "Latin"), ("3", "Digits"), ("Ω", "Greek"), ("Ж", "Cyrillic"),
     ("あ", "Hiragana"), ("カ", "Katakana"), ("한", "Hangul"), ("ش", "Arabic"), ("א", "Hebrew"), ("🚀", "Emoji")],
)
def test_script_registry_covers_required_scripts(value: str, expected: str) -> None:
    assert script_of(value) == expected


def test_token_classifier_protects_business_identifiers() -> None:
    text = "A-320 GB/T 7714-2015 v1.2.3 C:\\Program Files\\WF 10 kg https://example.test/a DOI 10.1000/xyz"
    tokens = classify_tokens(text)
    kinds = {item.kind for item in tokens}
    assert {"model_identifier", "standard_number", "version", "windows_path", "number_unit", "url", "doi"} <= kinds
    assert all(item.protected for item in tokens if item.kind in kinds - {"number", "latin_word"})


def test_business_hash_only_ignores_authorized_presentation_whitespace() -> None:
    assert business_content_hash(["中文  测试", ""]) == business_content_hash(["中文测试"])
    assert business_content_hash(["10 kg"]) == business_content_hash(["10kg"])
    assert business_content_hash(["10 kg"]) != business_content_hash(["11 kg"])
    assert exact_visible_text_hash(["中文  测试"]) != exact_visible_text_hash(["中文测试"])
    assert business_content_hash(["中文\n测试"]) == business_content_hash(["中文测试"])


def test_profile_registry_merges_inheritance_and_rejects_cycles() -> None:
    registry = ProfileRegistry({"base": {"fonts": {"ascii": "A", "eastAsia": "B"}}, "child": {"extends": "base", "fonts": {"ascii": "C"}}})
    assert registry.resolve("child")["fonts"] == {"ascii": "C", "eastAsia": "B"}
    with pytest.raises(ValueError, match="cycle"):
        ProfileRegistry({"a": {"extends": "b"}, "b": {"extends": "a"}})


def test_default_micro_profile_is_table_only_and_template_first() -> None:
    config = resolve_micro_typography_config({"enabled": True})
    table = config["table_defaults"]
    assert table["enabled"] is True
    assert table["style_name"] is None
    assert table["fonts"] == {}
    assert table["languages"] == {}
    assert table["font_size_pt"] is None
    assert table["horizontal_alignment"] == "auto"
    assert table["row_break_policy"] == "auto"
    assert table["cleanup"]["enabled"] is False
    assert config["language_profiles"] == {}
    assert config["location_profiles"] == {}


def test_strict_configuration_and_policy_property_trace() -> None:
    with pytest.raises(ValueError, match="Unknown micro_typography"):
        resolve_micro_typography_config({"enabled": True, "surprise": True})
    config = _config()
    config["location_profiles"]["table_body"]["font_size_pt"] = 9
    context = ContextPath("document", "main", "s1", "table_cell", "t1", "table.body", "table:1", "p1")
    span = LanguageSpan("s", "src", TextSpan(0, 2), "Han", "zh-CN", "cjk_text", False)
    policy = TextPolicyResolver(config).resolve(context, span)
    assert policy.properties["font.eastAsia"] == "宋体"
    assert policy.properties["font.size_pt"] == 9
    assert policy.resolution_trace["font.eastAsia"] == ("language_profile:zh_hans",)
    assert policy.resolution_trace["font.size_pt"] == ("location_profile:table_body",)


def test_analyzer_marks_field_and_table_contexts(tmp_path: Path) -> None:
    source = tmp_path / "contexts.docx"
    document = Document()
    paragraph = document.add_paragraph("结果")
    run = paragraph.add_run()
    field = OxmlElement("w:fldChar")
    field.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}fldCharType", "begin")
    run._r.append(field)
    run.add_text("域结果")
    table = document.add_table(rows=2, cols=1)
    table.cell(0, 0).text = "表头"
    table.cell(1, 0).text = "数据 A-320"
    document.save(source)
    analysis = MicroTypographyAnalyzer(_config()).analyze(source)
    assert any(item.context.semantic_role == "table.header" for item in analysis.paragraphs)
    assert any(item.context.semantic_role == "table.body" for item in analysis.paragraphs)
    assert any(span.protected for item in analysis.paragraphs for span in item.language_spans if "域结果" in item.text)
    assert any(span.token_type == "model_identifier" and span.protected for item in analysis.paragraphs for span in item.language_spans)


def test_registered_phase2_operations_and_capabilities() -> None:
    registry = default_operation_registry()
    required = {
        "micro.apply_character_profile", "apply_character_profile_to_span", "set_script_font_slots",
        "set_run_language", "split_run_at_grapheme_boundary", "cleanup.replace_text_span_exact",
        "remove_redundant_whitespace_span", "normalize_whitespace_span", "remove_redundant_tab",
        "cleanup.delete_safe_empty_paragraph", "consolidate_safe_empty_paragraphs", "mark_for_review",
        "micro.apply_table_profile",
    }
    assert required <= registry.names()
    assert {
        "micro_typography.character_profile", "micro_typography.exact_replace",
        "micro_typography.safe_paragraph_delete", "micro_typography.table_profile",
        "table.cell_alignment", "table.paragraph_normalization",
    } <= registry.capabilities()


def test_unified_table_profile_formats_cleans_and_is_idempotent(tmp_path: Path) -> None:
    source = tmp_path / "table-source.docx"
    first_output = tmp_path / "table-first.docx"
    second_output = tmp_path / "table-second.docx"
    document = Document()
    table = document.add_table(rows=4, cols=3)
    table.style = "Table Grid"
    table.cell(0, 0).merge(table.cell(0, 1)).text = "  一级表头  "
    table.cell(0, 2).text = " 分组 "
    for column, value in enumerate(("序号", "字段", "说明")):
        table.cell(1, column).text = value
    paragraph = table.cell(2, 0).paragraphs[0]
    paragraph.add_run("  中文")
    paragraph.runs[-1].add_break()
    paragraph.runs[-1].add_text("测试  ")
    table.cell(2, 1).text = " CSNS-2026-001  English  words "
    table.cell(2, 2).text = " 值 "
    table.cell(2, 2).add_paragraph("")
    table.cell(3, 0).text = "长行" * 80
    table.cell(3, 1).text = "B-2026-001"
    table.cell(3, 2).text = "完成"
    for row in table.rows:
        for cell in row.cells:
            for item in cell.paragraphs:
                item.paragraph_format.first_line_indent = Pt(12)
    document.save(source)

    config = _config()
    config["table_defaults"]["enabled"] = True
    config["table_defaults"]["style_name"] = "Table Grid"
    config["table_defaults"]["fonts"] = {
        "ascii": "Times New Roman", "hAnsi": "Times New Roman",
        "eastAsia": "宋体", "cs": "Times New Roman",
    }
    config["table_defaults"]["languages"] = {"val": "en-US", "eastAsia": "zh-CN"}
    config["table_defaults"]["font_size_pt"] = 10.5
    config["table_defaults"]["format_protected_text"] = True
    config["table_defaults"]["horizontal_alignment"] = "center"
    config["table_defaults"]["row_break_policy"] = "auto"
    config["table_defaults"]["long_row_character_threshold"] = 100
    config["table_defaults"]["cleanup"].update({
        "enabled": True,
        "trim_cell_edges": True,
        "collapse_redundant_spaces": True,
        "remove_manual_line_breaks": True,
        "remove_redundant_tabs": True,
        "delete_redundant_empty_paragraphs": True,
    })
    planned = MicroTypographyPlanner(config).plan(MicroTypographyAnalyzer(config).analyze(source))
    assert planned.intents
    assert all(RefinementIntent.from_dict(intent) for intent in planned.intents)
    service = MicroTypographyService(config)
    first = service.apply(source, first_output, report_dir=tmp_path / "table-reports-first")
    assert first["status"] == "passed"

    reopened = Document(first_output)
    result_table = reopened.tables[0]
    assert result_table.style.name == "Table Grid"
    assert result_table.cell(2, 0).text == "中文测试"
    assert result_table.cell(2, 1).text == "CSNS-2026-001 English words"
    assert result_table.cell(2, 2).text == "值"
    assert len(result_table.cell(2, 2).paragraphs) == 1

    seen = set()
    for row_index, row in enumerate(result_table.rows):
        for cell in row.cells:
            if cell._tc in seen:
                continue
            seen.add(cell._tc)
            assert cell.vertical_alignment == WD_CELL_VERTICAL_ALIGNMENT.CENTER
            for item in cell.paragraphs:
                assert item.alignment == WD_ALIGN_PARAGRAPH.CENTER
                assert item.paragraph_format.left_indent.pt == 0
                assert item.paragraph_format.right_indent.pt == 0
                assert item.paragraph_format.first_line_indent.pt == 0
                for run in item.runs:
                    if not run.text:
                        continue
                    fonts = run._r.get_or_add_rPr().get_or_add_rFonts()
                    assert fonts.get(qn("w:eastAsia")) == "宋体"
                    assert fonts.get(qn("w:ascii")) == "Times New Roman"
                    assert fonts.get(qn("w:hAnsi")) == "Times New Roman"
                    assert run.font.size.pt == 10.5
                    if row_index < 2:
                        assert run.bold is True

    for row_index in (0, 1):
        tr_pr = result_table.rows[row_index]._tr.get_or_add_trPr()
        assert any(etree.QName(child).localname == "tblHeader" for child in tr_pr)
    short_row_pr = result_table.rows[2]._tr.get_or_add_trPr()
    long_row_pr = result_table.rows[3]._tr.get_or_add_trPr()
    assert any(etree.QName(child).localname == "cantSplit" for child in short_row_pr)
    assert not any(etree.QName(child).localname == "cantSplit" for child in long_row_pr)

    second = service.apply(first_output, second_output, report_dir=tmp_path / "table-reports-second")
    assert second["status"] == "passed"
    assert second["changed_operation_count"] == 0


def test_service_applies_exact_cleanup_preserves_business_content_and_is_idempotent(tmp_path: Path) -> None:
    source = tmp_path / "source.docx"
    first_output = tmp_path / "first.docx"
    second_output = tmp_path / "second.docx"
    document = Document()
    document.add_paragraph("  中文  测试 ，English  words A-320 10 kg https://example.test/a")
    document.add_paragraph("")
    document.add_paragraph("")
    table = document.add_table(rows=2, cols=1)
    table.cell(0, 0).text = " 表头  数据 "
    table.cell(1, 0).text = " English  words "
    document.save(source)
    original_bytes = source.read_bytes()

    config = _config(cleanup=True, blanks=True)
    planned = MicroTypographyPlanner(config).plan(MicroTypographyAnalyzer(config).analyze(source))
    character_by_source: dict[str, set[str]] = {}
    for intent in planned.intents:
        if intent["action"] == "micro.apply_character_profile":
            character_by_source.setdefault(intent["source_ids"][0], set()).add(intent["intent_id"])
    for intent in planned.intents:
        if intent["action"] == "cleanup.replace_text_span_exact" and intent["source_ids"][0] in character_by_source:
            assert character_by_source[intent["source_ids"][0]] <= set(intent["depends_on"])
    deletions = [intent for intent in planned.intents if intent["action"] == "cleanup.delete_safe_empty_paragraph"]
    non_deletions = {intent["intent_id"] for intent in planned.intents if intent["action"] != "cleanup.delete_safe_empty_paragraph"}
    assert deletions and non_deletions <= set(deletions[0]["depends_on"])
    assert all(deletions[index - 1]["intent_id"] in deletions[index]["depends_on"] for index in range(1, len(deletions)))

    service = MicroTypographyService(config)
    first = service.apply(source, first_output, report_dir=tmp_path / "reports_first")
    assert first["status"] == "passed"
    assert source.read_bytes() == original_bytes
    reopened = Document(first_output)
    assert reopened.paragraphs[0].text == "中文测试，English  words A-320 10 kg https://example.test/a"
    assert len(reopened.paragraphs) == 2
    assert reopened.tables[0].cell(0, 0).text == " 表头  数据 "
    assert reopened.tables[0].cell(1, 0).text == " English  words "
    fidelity = json.loads((tmp_path / "reports_first" / "text_fidelity_report.json").read_text(encoding="utf-8"))
    assert fidelity["status"] == "passed"
    assert fidelity["business_content_invariant"] is True

    second = service.apply(first_output, second_output, report_dir=tmp_path / "reports_second")
    assert second["status"] == "passed"
    assert second["changed_operation_count"] == 0
    assert Document(second_output).paragraphs[0].text == reopened.paragraphs[0].text


def test_dry_run_writes_reports_but_no_output(tmp_path: Path) -> None:
    source = tmp_path / "source.docx"
    Document().save(source)
    config = _config(cleanup=True)
    config["mode"] = "dry_run"
    target = tmp_path / "must-not-exist.docx"
    result = MicroTypographyService(config).apply(source, target, report_dir=tmp_path / "reports")
    assert result["status"] == "planned"
    assert not target.exists()
    assert (tmp_path / "reports" / "micro_typography_plan.json").exists()


def test_no_break_hyphen_has_consistent_visible_span_mapping(tmp_path: Path) -> None:
    source = tmp_path / "no-break-hyphen.docx"
    output = tmp_path / "no-break-hyphen-output.docx"
    document = Document()
    paragraph = document.add_paragraph()
    run = paragraph.add_run("图4")
    run._r.append(OxmlElement("w:noBreakHyphen"))
    run.add_text("8\u2003激光载荷软件框架")
    document.save(source)

    config = _config()
    analysis = MicroTypographyAnalyzer(config).analyze(source)
    item = analysis.paragraphs[0]
    assert item.text == "图4‑8\u2003激光载荷软件框架"
    hyphen = next(span for span in item.language_spans if "‑" in span.sample)
    assert hyphen.protected is True
    assert "structure:noBreakHyphen" in hyphen.protection_reasons
    result = MicroTypographyService(config).apply(source, output, report_dir=tmp_path / "reports")
    assert result["status"] == "passed"
    assert output.exists()


def test_random_grapheme_partitions_never_split_clusters() -> None:
    randomizer = random.Random(20260728)
    clusters = ["中", "A", "e\u0301", "👩‍🚀", "क", "️", "한", "Ω"]
    for _ in range(200):
        selected = [randomizer.choice(clusters) for _ in range(randomizer.randint(1, 40))]
        text = "".join(selected)
        values = segment_graphemes(text)
        assert "".join(item.text for item in values) == text
        boundaries = grapheme_boundaries(text)
        assert all(item.start in boundaries and item.end in boundaries for item in values)


def test_cli_phase2_flags_override_profile_deterministically() -> None:
    args = build_parser().parse_args([
        "process", "--input", "in.docx", "--output", "out", "--micro-typography",
        "--cleanup-whitespace", "--no-cleanup-blank-paragraphs", "--safety-level", "strict",
        "--render-validation", "word", "--emit-language-report", "--emit-cleanup-report",
    ])
    config = _config_from_args(args)
    micro = config.refinement["micro_typography"]
    assert config.refinement["enabled"] is True
    assert micro["enabled"] is True
    assert micro["cleanup"]["spaces"]["enabled"] is True
    assert micro["cleanup"]["tabs"]["enabled"] is True
    assert micro["cleanup"]["blank_paragraphs"]["enabled"] is False
    assert micro["safety_level"] == "strict"
    assert micro["render_validation"] == "word"
