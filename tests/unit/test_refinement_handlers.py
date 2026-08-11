from __future__ import annotations

from pathlib import Path
import os
import zipfile

import pytest
from docx import Document
from docx.enum.section import WD_SECTION
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches
from lxml import etree

from document_engine.renderer.operation_executor import execute_operation
from document_engine.renderer.source_locator import SourceLocator
from document_engine.refinement.micro_typography.profiles.defaults import default_micro_typography_config
from document_engine.utils.errors import SourceReferenceError


ROOT = Path(__file__).resolve().parents[2]
SAMPLE_IMAGE = ROOT / "examples" / "enterprise" / "sample.png"


def _operation(name: str, identifier: str, source_ref=None, *, value=None, span=None, critical=True, capabilities=()):
    return {
        "operation": name,
        "handler": name,
        "operation_id": identifier,
        "node_id": "node",
        "source_id": source_ref.source_id if source_ref else "",
        "source_refs": [source_ref] if source_ref else [],
        "value": value or {},
        "text_span": span,
        "critical": critical,
        "preconditions": {"required_capabilities": list(capabilities)},
        "expected_effects": {"field_delta": {}, "media_invariant": True, "relationship_invariant": True},
        "idempotency_key": f"idem:{identifier}",
        "origin_intent_id": f"intent:{identifier}",
    }


def _fixture(path: Path) -> None:
    document = Document()
    document.add_paragraph("Heading", style="Heading 1")
    document.add_paragraph("List item")
    document.add_paragraph("Formula")
    document.add_paragraph("Appendix A")
    document.add_paragraph("Reference entry")
    table = document.add_table(rows=3, cols=2)
    table.cell(0, 0).text = "Name"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Long descriptive label"
    table.cell(1, 1).text = "1.25"
    table.cell(2, 0).text = "Other"
    table.cell(2, 1).text = "-2"
    picture = document.add_paragraph()
    picture.add_run().add_picture(str(SAMPLE_IMAGE), width=Inches(8.0))
    document.add_section(WD_SECTION.NEW_PAGE)
    document.save(path)


def _refs(locator: SourceLocator):
    paragraphs = [item.source_ref for item in locator.blocks.values() if item.kind == "paragraph"]
    table = next(item.source_ref for item in locator.blocks.values() if item.kind == "table")
    figure = next(item.source_ref for item in locator.blocks.values() if item.kind == "figure_container")
    return paragraphs, table, figure


def test_character_profiles_after_omml_use_shared_wml_coordinates(tmp_path: Path) -> None:
    path = tmp_path / "character-profile-after-formula.docx"
    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run("prefix ")
    formula = OxmlElement("m:oMath")
    formula_run = OxmlElement("m:r")
    formula_text = OxmlElement("m:t")
    formula_text.text = "FORMULA-TEXT-MUST-NOT-OFFSET-WML"
    formula_run.append(formula_text)
    formula.append(formula_run)
    paragraph._p.append(formula)
    paragraph.add_run("1000 mm tail")
    document.save(path)

    locator = SourceLocator(path)
    source_ref = next(item.source_ref for item in locator.blocks.values() if item.kind == "paragraph")
    first = execute_operation(
        _operation(
            "micro.apply_character_profile",
            "profile-number",
            source_ref,
            span={"start": 7, "end": 11},
            value={"expected_text": "1000", "properties": {"font.ascii": "Times New Roman"}},
        ),
        locator,
    )
    adjacent = execute_operation(
        _operation(
            "micro.apply_character_profile",
            "profile-space",
            source_ref,
            span={"start": 11, "end": 12},
            value={"expected_text": " ", "properties": {"font.ascii": "Times New Roman"}},
        ),
        locator,
    )

    assert first.status == adjacent.status == "success"
    resolved = locator.resolve_run_span(source_ref, {"start": 0, "end": 19})
    assert resolved.visible_text == "prefix 1000 mm tail"
    assert any(etree.QName(node).localname == "oMath" for node in locator.document._element.iter())


def test_numbering_table_section_image_and_paragraph_handlers(tmp_path: Path) -> None:
    path = tmp_path / "handlers.docx"
    _fixture(path)
    locator = SourceLocator(path)
    paragraphs, table, figure = _refs(locator)

    heading = execute_operation(_operation("numbering.apply_heading", "heading", paragraphs[0], value={"level": 12, "scheme": "chapter_decimal"}), locator)
    heading_reused = execute_operation(_operation("numbering.apply_heading", "heading-again", paragraphs[0], value={"level": 1}), locator)
    list_result = execute_operation(_operation("numbering.apply_list", "list", paragraphs[1], value={"role": "list.item"}), locator)
    assert heading.status == heading_reused.status == list_result.status == "success"
    assert heading.actual_value["level"] == 8
    assert heading_reused.actual_value["status"] == "reused"

    page_numbering = execute_operation(
        _operation(
            "section.configure_page_numbering",
            "page-numbering",
            paragraphs[1],
            value={"front_format": "lowerRoman", "front_start": 1, "body_format": "decimal", "body_start": 1},
        ),
        locator,
    )
    page_numbering_reused = execute_operation(
        _operation(
            "section.configure_page_numbering",
            "page-numbering-again",
            paragraphs[1],
            value={"front_format": "lowerRoman", "front_start": 1, "body_format": "decimal", "body_start": 1},
        ),
        locator,
    )
    assert page_numbering.actual_effects == {"section_delta": 1, "paragraph_delta": 1}
    assert page_numbering_reused.actual_value["status"] == "reused"

    formatted = execute_operation(_operation("table.format", "table", table, value={"repeat_header": True, "allow_row_break": False}), locator)
    assert formatted.status == "success"
    assert sum(formatted.actual_value["grid_widths_twips"]) == 8640
    assert formatted.actual_value["rows_updated"] == 3

    preserved = execute_operation(
        _operation(
            "table.format", "table-preserve", table,
            value={"repeat_header": True, "width_policy": "preserve", "row_break_policy": "auto"},
        ),
        locator,
    )
    assert preserved.status == "success"
    assert preserved.actual_value["width_policy"] == "preserve"
    assert preserved.actual_value["grid_widths_twips"] == []

    section = execute_operation(_operation("section.wrap_landscape", "section", table), locator)
    section_reused = execute_operation(_operation("section.wrap_landscape", "section-again", table), locator)
    assert section.actual_effects["section_delta"] == 2
    assert section_reused.actual_value["status"] == "reused"

    image = execute_operation(_operation("image.fit", "image", figure, value={"max_width_inches": 6.0, "preserve_aspect_ratio": True}), locator)
    bad_image = execute_operation(_operation("image.fit", "bad-image", figure, value={"max_width_inches": 6.0, "preserve_aspect_ratio": False}), locator)
    assert image.actual_value["extent_elements_resized"] >= 1
    assert bad_image.status == "failed"

    for name, ref, value in (
        ("formula.format", paragraphs[2], {"keep_together": True}),
        ("paragraph.format_semantic", paragraphs[1], {"keep_together": True}),
        ("appendix.format_heading", paragraphs[3], {"page_break_before": True}),
        ("bibliography.format_entry", paragraphs[4], {"hanging_indent_inches": 0.3}),
    ):
        result = execute_operation(_operation(name, name, ref, value=value), locator)
        assert result.status == "success"
        assert result.actual_effects["layout_changed"] is True


def test_table_header_bold_runs_once_after_top_position_validation(tmp_path: Path) -> None:
    path = tmp_path / "validated-header.docx"
    document = Document()
    table = document.add_table(rows=3, cols=2)
    table.cell(0, 0).text = "序号"
    table.cell(0, 1).text = "项目名称"
    table.cell(1, 0).text = "1"
    table.cell(1, 1).text = "项目 A"
    table.cell(2, 0).text = "2"
    table.cell(2, 1).text = "项目 B"
    document.save(path)
    locator = SourceLocator(path)
    table_ref = next(item.source_ref for item in locator.blocks.values() if item.kind == "table")
    profile = default_micro_typography_config()["table_defaults"]

    first = execute_operation(
        _operation("micro.apply_table_profile", "header-once", table_ref, value={"profile": profile}),
        locator,
    )
    second = execute_operation(
        _operation("micro.apply_table_profile", "header-once-again", table_ref, value={"profile": profile}),
        locator,
    )

    assert first.status == second.status == "success"
    assert first.actual_value["header_validation"]["source"] == "top_row_content"
    assert first.actual_value["header_validation"]["position_valid"] is True
    assert first.actual_value["header_bold"]["passes"] == 1
    assert first.actual_value["header_bold"]["changed_run_count"] == 2
    assert second.actual_value["header_bold"]["passes"] == 1
    assert second.actual_value["header_bold"]["changed_run_count"] == 0
    assert all(run.bold is True for cell in locator.document.tables[0].rows[0].cells for run in cell.paragraphs[0].runs)


def test_table_header_formatting_is_skipped_when_top_row_is_not_header_like(tmp_path: Path) -> None:
    path = tmp_path / "no-header.docx"
    document = Document()
    table = document.add_table(rows=2, cols=1)
    table.cell(0, 0).text = "这是一个较长的叙述句子，虽然放在第一行，但它不是列标签，所以不应自动强化。"
    table.cell(1, 0).text = "后续叙述"
    document.save(path)
    locator = SourceLocator(path)
    table_ref = next(item.source_ref for item in locator.blocks.values() if item.kind == "table")
    profile = default_micro_typography_config()["table_defaults"]

    result = execute_operation(
        _operation("micro.apply_table_profile", "header-position-guard", table_ref, value={"profile": profile}),
        locator,
    )

    assert result.status == "success"
    assert result.actual_value["header_rows"] == 0
    assert result.actual_value["header_validation"]["source"] == "not_proven"
    assert result.actual_value["header_bold"]["status"] == "skipped"
    assert all(run.bold is None for run in locator.document.tables[0].cell(0, 0).paragraphs[0].runs)


def test_toc_metadata_header_footer_and_error_paths(tmp_path: Path) -> None:
    path = tmp_path / "document.docx"
    _fixture(path)
    locator = SourceLocator(path)
    paragraphs, _, _ = _refs(locator)

    toc = execute_operation(_operation("toc.insert", "toc", paragraphs[0], value={"instruction": "TOC \\o \"1-3\" \\h", "cached_result": "Contents"}), locator)
    toc_reused = execute_operation(_operation("toc.insert", "toc-again", paragraphs[0], value={"instruction": "TOC \\o \"1-3\""}), locator)
    assert toc.actual_effects["field_delta"] == {"TOC": 1}
    assert toc_reused.actual_value["status"] == "reused"

    metadata = execute_operation(_operation("metadata.set_core", "metadata", value={"title": "Report", "author": "Codex"}), locator)
    metadata_reused = execute_operation(_operation("metadata.set_core", "metadata-again", value={"author": "Codex", "title": "Report"}), locator)
    metadata_bad = execute_operation(_operation("metadata.set_core", "metadata-bad", value={"classification": "secret"}), locator)
    assert metadata.actual_effects["metadata_changed"] is True
    assert metadata_reused.actual_value["status"] == "reused"
    assert metadata_bad.status == "failed"

    footer = execute_operation(_operation("header_footer.set_page_fields", "footer", value={"pattern": "Page {PAGE} of {NUMPAGES}"}), locator)
    footer_reused = execute_operation(_operation("header_footer.set_page_fields", "footer-again", value={"pattern": "Page {PAGE}"}), locator)
    footer_bad = execute_operation(_operation("header_footer.set_page_fields", "footer-bad", value={"pattern": "page"}), locator)
    assert footer.actual_value["sections_written"] >= 1
    assert footer_reused.actual_value["sections_reused"] >= 1
    assert footer_bad.status == "failed"

    unsupported = execute_operation(_operation("not.registered", "unsupported", paragraphs[0]), locator)
    review = execute_operation(_operation("bookmark.add", "unsafe", paragraphs[0], value={"name": "1 unsafe"}, critical=False), locator)
    assert unsupported.status == "unsupported"
    assert review.status == "review_required"


def test_source_locator_resolves_spans_fields_sections_and_failures(tmp_path: Path) -> None:
    path = tmp_path / "locator.docx"
    _fixture(path)
    locator = SourceLocator(path)
    paragraphs, _, _ = _refs(locator)
    first = paragraphs[0]

    span = locator.resolve_run_span(first, {"start": 0, "end": 7})
    assert span.visible_text == "Heading"
    with pytest.raises(SourceReferenceError, match="outside"):
        locator.resolve_run_span(first, {"start": 0, "end": 100})
    with pytest.raises(SourceReferenceError, match="kind"):
        locator.resolve(first, expected_kind="table")
    assert locator.resolve_section_boundary(first) is not None
    assert locator.resolve_header_footer(0, "header") is not None
    assert locator.resolve_header_footer(0, "footer") is not None
    assert locator.resolve_header_footer(0, "first_page_header") is not None
    assert locator.resolve_header_footer(0, "first_page_footer") is not None
    with pytest.raises(SourceReferenceError, match="out of range"):
        locator.resolve_header_footer(99)
    with pytest.raises(SourceReferenceError, match="Unsupported"):
        locator.resolve_header_footer(0, "sidebar")
    locator.register_generated("generated:test", object())
    assert locator.resolve_generated("generated:test") is not None
    with pytest.raises(SourceReferenceError, match="not registered"):
        locator.resolve_generated("missing")
    generation = locator._generation
    locator.invalidate()
    assert locator._generation == generation + 1


def test_note_handler_styles_real_footnote_part_without_text_rewrite(tmp_path: Path) -> None:
    path = tmp_path / "footnotes.docx"
    document = Document()
    document.add_paragraph("Body with note")
    document.save(path)
    _inject_footnote_part(path)
    locator = SourceLocator(path)

    result = execute_operation(
        _operation(
            "notes.apply_style",
            "notes",
            value={
                "part_name": "word/footnotes.xml",
                "semantic_role": "footnote.normal",
                "style_binding": {"style_id": "Normal", "style_name": "Normal"},
            },
        ),
        locator,
    )
    assert result.status == "success"
    assert result.actual_value["paragraphs_changed"] == 1
    locator.document.save(path)
    with zipfile.ZipFile(path) as archive:
        root = etree.fromstring(archive.read("word/footnotes.xml"))
    style = root.find(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pStyle")
    assert style is not None and style.get(qn("w:val")) == "Normal"
    assert b"Footnote business text" in etree.tostring(root)


def _inject_footnote_part(path: Path) -> None:
    with zipfile.ZipFile(path) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    content_types = etree.fromstring(parts["[Content_Types].xml"])
    override = etree.Element("{http://schemas.openxmlformats.org/package/2006/content-types}Override")
    override.set("PartName", "/word/footnotes.xml")
    override.set("ContentType", "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml")
    content_types.append(override)
    parts["[Content_Types].xml"] = etree.tostring(content_types, xml_declaration=True, encoding="UTF-8", standalone=True)

    relationships = etree.fromstring(parts["word/_rels/document.xml.rels"])
    relation = etree.Element("{http://schemas.openxmlformats.org/package/2006/relationships}Relationship")
    relation.set("Id", "rIdFootnotes")
    relation.set("Type", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes")
    relation.set("Target", "footnotes.xml")
    relationships.append(relation)
    parts["word/_rels/document.xml.rels"] = etree.tostring(relationships, xml_declaration=True, encoding="UTF-8", standalone=True)

    document = etree.fromstring(parts["word/document.xml"])
    run = document.find(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}r")
    reference = OxmlElement("w:footnoteReference")
    reference.set(qn("w:id"), "1")
    run.append(reference)
    parts["word/document.xml"] = etree.tostring(document, xml_declaration=True, encoding="UTF-8", standalone=True)
    parts["word/footnotes.xml"] = (
        b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        b'<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        b'<w:footnote w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
        b'<w:footnote w:id="0"><w:p><w:r><w:continuationSeparator/></w:r></w:p></w:footnote>'
        b'<w:footnote w:id="1"><w:p><w:r><w:t>Footnote business text</w:t></w:r></w:p></w:footnote>'
        b'</w:footnotes>'
    )
    temporary = path.with_name(f".{path.name}.notes.tmp")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, payload in parts.items():
            archive.writestr(name, payload)
    os.replace(temporary, path)
