from __future__ import annotations

import json
import random
from pathlib import Path

import pytest
from docx import Document
from docx.oxml import OxmlElement

from document_engine.refinement.micro_typography.analyzer import MicroTypographyAnalyzer
from document_engine.refinement.micro_typography.configuration import resolve_micro_typography_config
from document_engine.refinement.micro_typography.hashing import business_content_hash, exact_visible_text_hash
from document_engine.refinement.micro_typography.policy_resolver import TextPolicyResolver
from document_engine.refinement.micro_typography.profiles.defaults import default_micro_typography_config
from document_engine.refinement.micro_typography.profiles.registry import ProfileRegistry
from document_engine.refinement.micro_typography.segmentation.grapheme_segmenter import grapheme_boundaries, segment_graphemes
from document_engine.refinement.micro_typography.segmentation.script_segmenter import script_of
from document_engine.refinement.micro_typography.segmentation.token_classifier import classify_tokens
from document_engine.refinement.micro_typography.service import MicroTypographyService
from document_engine.refinement.micro_typography.contracts import ContextPath, LanguageSpan
from document_engine.refinement.contracts import TextSpan
from document_engine.renderer.operation_registry import default_operation_registry
from document_engine.cli.main import _config_from_args, build_parser


def _config(*, cleanup: bool = False, blanks: bool = False) -> dict:
    value = default_micro_typography_config()
    value["enabled"] = True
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


def test_profile_registry_merges_inheritance_and_rejects_cycles() -> None:
    registry = ProfileRegistry({"base": {"fonts": {"ascii": "A", "eastAsia": "B"}}, "child": {"extends": "base", "fonts": {"ascii": "C"}}})
    assert registry.resolve("child")["fonts"] == {"ascii": "C", "eastAsia": "B"}
    with pytest.raises(ValueError, match="cycle"):
        ProfileRegistry({"a": {"extends": "b"}, "b": {"extends": "a"}})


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
    }
    assert required <= registry.names()
    assert {"micro_typography.character_profile", "micro_typography.exact_replace", "micro_typography.safe_paragraph_delete"} <= registry.capabilities()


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

    service = MicroTypographyService(_config(cleanup=True, blanks=True))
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
