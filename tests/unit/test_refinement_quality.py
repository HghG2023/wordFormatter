from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Inches

from document_engine.quality.field_validation import validate_fields
from document_engine.quality.layout_validation import validate_layout
from document_engine.quality.refinement_integrity import canonical_package_fingerprint, compare_refinement_integrity
from document_engine.quality.visual_regression import compare_pdf
from document_engine.input.package_inventory import inspect_docx_package
from document_engine.refinement.contracts import ExpectedEffects, RefinementIntent, RefinementPlan, TextSpan
from document_engine.renderer.operation_executor import execute_operation
from document_engine.renderer.source_locator import SourceLocator


ROOT = Path(__file__).resolve().parents[2]
SAMPLE_IMAGE = ROOT / "examples" / "enterprise" / "sample.png"


def _operation(name: str, source_ref, *, value, span):
    return {
        "operation": name,
        "handler": name,
        "operation_id": "field",
        "source_id": source_ref.source_id,
        "source_refs": [source_ref],
        "value": value,
        "text_span": span,
        "critical": True,
        "expected_effects": {"field_delta": {"REF": 1}},
        "idempotency_key": "field",
        "origin_intent_id": "field",
    }


def test_field_validation_reports_broken_target_and_freshness(tmp_path: Path) -> None:
    path = tmp_path / "fields.docx"
    document = Document()
    document.add_paragraph("See 1")
    document.save(path)
    locator = SourceLocator(path)
    reference = next(iter(locator.blocks.values())).source_ref
    result = execute_operation(
        _operation(
            "field.create_ref",
            reference,
            value={"instruction": "REF missing_bookmark \\h", "cached_result": "1"},
            span={"start": 4, "end": 5},
        ),
        locator,
    )
    assert result.status == "success"
    locator.document.save(path)

    report = validate_fields(
        path,
        RefinementPlan(source_sha256="sha256:source"),
        {"freshness": "stale_requires_open", "require_fresh_results": True},
    )
    codes = {item["code"] for item in report["issues"]}
    assert report["status"] == "failed"
    assert {"broken_reference_target", "fresh_field_results_required"} <= codes
    assert report["field_counts"] == {"REF": 1}

    review = validate_fields(
        path,
        RefinementPlan(
            source_sha256="sha256:source",
            quality_policy={"fail_on_broken_reference": False},
        ),
        {"freshness": "skipped", "require_fresh_results": False},
    )
    assert review["status"] == "review_required"
    assert review["issues"][0]["blocking"] is False


def test_field_validation_downgrades_unchanged_source_issue_to_review(tmp_path: Path) -> None:
    source = tmp_path / "source-fields.docx"
    output = tmp_path / "output-fields.docx"
    document = Document()
    document.add_paragraph("See 1")
    document.save(source)
    locator = SourceLocator(source)
    reference = next(iter(locator.blocks.values())).source_ref
    result = execute_operation(
        _operation(
            "field.create_ref",
            reference,
            value={"instruction": "REF missing_bookmark \\h", "cached_result": "1"},
            span={"start": 4, "end": 5},
        ),
        locator,
    )
    assert result.status == "success"
    locator.document.save(source)
    shutil.copy2(source, output)

    report = validate_fields(
        output,
        RefinementPlan(source_sha256="sha256:source"),
        {"freshness": "skipped", "require_fresh_results": False},
        baseline_docx=source,
    )

    assert report["status"] == "review_required"
    assert report["issues"][0]["code"] == "broken_reference_target"
    assert report["issues"][0]["preexisting"] is True
    assert report["issues"][0]["blocking"] is False


def test_field_validation_reports_unclosed_field(tmp_path: Path) -> None:
    path = tmp_path / "broken.docx"
    document = Document()
    paragraph = document.add_paragraph()
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.text = " PAGE "
    run._r.extend([begin, instruction])
    document.save(path)

    report = validate_fields(path, RefinementPlan(), {"freshness": "skipped", "require_fresh_results": False})
    assert any(item["code"] == "broken_complex_field" for item in report["issues"])


def test_layout_and_visual_reports_cover_review_and_block_paths(tmp_path: Path) -> None:
    path = tmp_path / "layout.docx"
    document = Document()
    table = document.add_table(rows=26, cols=1)
    for index, row in enumerate(table.rows):
        row.cells[0].text = str(index)
    document.add_paragraph().add_run().add_picture(str(SAMPLE_IMAGE), width=Inches(8.0))
    document.save(path)

    layout = validate_layout(path)
    assert layout["status"] == "failed"
    assert {"long_table_header_not_repeated", "image_exceeds_safe_page_width"} <= {item["code"] for item in layout["issues"]}

    missing = compare_pdf(tmp_path / "missing.pdf")
    assert missing["status"] == "skipped"
    baseline = tmp_path / "baseline.pdf"
    actual = tmp_path / "actual.pdf"
    baseline.write_bytes(b"%PDF-1.4\n/Type /Page\n")
    actual.write_bytes(b"%PDF-1.4\n/Type /Page\n/Type /Page\n")
    visual = compare_pdf(actual, baseline)
    assert visual["status"] == "review_required"
    assert visual["issues"][0]["code"] == "pdf_page_count_changed"


def test_layout_report_resolves_word_default_section_and_page_number_values(tmp_path: Path) -> None:
    path = tmp_path / "word-default-section-values.docx"
    document = Document()
    document.add_paragraph("Body")
    section = document.sections[-1]._sectPr
    page_number = OxmlElement("w:pgNumType")
    page_number.set(qn("w:start"), "1")
    section.append(page_number)
    document.save(path)

    reported = validate_layout(path)["sections"][0]

    assert reported["break_type"] == "nextPage"
    assert reported["page_number_format"] == "decimal"
    assert reported["page_number_start"] == 1


def test_plan_aware_integrity_detects_unplanned_business_change(tmp_path: Path) -> None:
    source = tmp_path / "source.docx"
    output = tmp_path / "output.docx"
    document = Document()
    document.add_paragraph("Business fact")
    document.save(source)
    shutil.copy2(source, output)
    assert canonical_package_fingerprint(source) == canonical_package_fingerprint(output)

    changed = Document(output)
    changed.paragraphs[0].text = "Changed fact"
    changed.save(output)
    report = compare_refinement_integrity(source, output, RefinementPlan(source_sha256="sha256:source"))
    assert report["status"] == "failed"
    assert "semantic_business_text_changed_outside_plan" in {item["code"] for item in report["issues"]}


def test_integrity_preserves_existing_tc_field_around_heading_prefix_migration(tmp_path: Path) -> None:
    source = tmp_path / "heading-with-tc-source.docx"
    output = tmp_path / "heading-with-tc-output.docx"
    document = Document()
    paragraph = document.add_paragraph("1 Heading")
    tc_field = OxmlElement("w:fldSimple")
    tc_field.set(qn("w:instr"), ' TC "Heading" \\l 1 ')
    paragraph._p.append(tc_field)
    document.save(source)
    shutil.copy2(source, output)

    locator = SourceLocator(output)
    source_ref = next(iter(locator.blocks.values())).source_ref
    operation = _operation(
        "numbering.apply_heading",
        source_ref,
        value={
            "level": 1,
            "manual_prefix": "1 ",
            "manual_prefix_span": [0, 2],
            "fallback": {"enabled": True},
        },
        span={"start": 0, "end": 2},
    )
    assert execute_operation(operation, locator).status == "success"
    locator.document.save(output)

    plan = RefinementPlan(
        source_sha256="sha256:source",
        intents=[RefinementIntent(
            intent_id="heading-numbering",
            plugin="heading_numbering",
            action="numbering.apply_heading",
            domain="numbering",
            target_object_id="",
            source_ids=[source_ref.source_id],
            anchor="inside",
            text_span=TextSpan(0, 2),
            depends_on=[],
            preconditions={"expected_text": "1 "},
            expected_effects=ExpectedEffects(
                literal_business_text_change_allowed=True,
                numbering_changes=["heading.level_1"],
            ),
            risk="low",
            on_failure="block",
            idempotency_key="heading-numbering",
            rollback_group="heading-numbering",
            rule_id="heading-numbering-test",
            confidence=1.0,
            reason="test",
            value={"manual_prefix_span": [0, 2], "manual_prefix": "1 "},
        )],
    )

    report = compare_refinement_integrity(source, output, plan)
    assert report["status"] == "passed"
    assert report["semantic_business_text_hash"]["expected"] == report["semantic_business_text_hash"]["after"]


def test_package_inventory_ignores_zip_directory_markers(tmp_path: Path) -> None:
    source = tmp_path / "with-directories.docx"
    resaved = tmp_path / "resaved.docx"
    document = Document()
    document.add_paragraph("Directory markers are not OPC parts")
    document.save(source)
    with zipfile.ZipFile(source, "a") as archive:
        archive.writestr("word/media/", b"")
        archive.writestr("customXml/", b"")

    before = inspect_docx_package(source)
    assert all(not item["part_name"].endswith("/") for item in before["parts"])
    assert all(not item["part_name"].endswith("/") for item in before["media"])
    assert before["package_part_count"] == len(before["parts"])

    Document(source).save(resaved)
    after = inspect_docx_package(resaved)
    assert {item["part_name"] for item in before["parts"]} == {item["part_name"] for item in after["parts"]}
    assert {item["part_name"] for item in before["media"]} == {item["part_name"] for item in after["media"]}


def test_paragraph_tab_stops_are_not_counted_as_business_text(tmp_path: Path) -> None:
    source = tmp_path / "tab-stop-source.docx"
    output = tmp_path / "tab-stop-output.docx"
    document = Document()
    paragraph = document.add_paragraph("Business text")
    paragraph.paragraph_format.tab_stops.add_tab_stop(Inches(1.0))
    document.save(source)

    changed = Document(source)
    p_pr = changed.paragraphs[0]._p.get_or_add_pPr()
    for child in list(p_pr):
        if child.tag == qn("w:tabs"):
            p_pr.remove(child)
    changed.save(output)

    report = compare_refinement_integrity(source, output, RefinementPlan(source_sha256="sha256:source"))
    assert report["status"] == "passed"
    assert report["literal_text_hash"]["before"] == report["literal_text_hash"]["after"]


def test_plan_aware_integrity_detects_same_count_relationship_retarget(tmp_path: Path) -> None:
    source = tmp_path / "relationship-source.docx"
    output = tmp_path / "relationship-output.docx"
    document = Document()
    paragraph = document.add_paragraph("Link ")
    relationship_id = paragraph.part.relate_to("https://example.com/a", RT.HYPERLINK, is_external=True)
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), relationship_id)
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "example"
    run.append(text)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)
    document.save(source)

    relationship_part = "word/_rels/document.xml.rels"
    temporary = tmp_path / "relationship-rewrite.docx"
    with zipfile.ZipFile(source) as before, zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as after:
        for info in before.infolist():
            payload = before.read(info.filename)
            if info.filename == relationship_part:
                payload = payload.replace(b"https://example.com/a", b"https://example.com/b")
            after.writestr(info, payload)
    temporary.replace(output)

    report = compare_refinement_integrity(source, output, RefinementPlan(source_sha256="sha256:source"))

    assert report["status"] == "failed"
    assert report["actual_effects"]["relationship_delta"] == 0
    assert report["relationships"]["unapproved_change_count"] == 2
    assert "relationship_target_invariant_violated" in {item["code"] for item in report["issues"]}

    review_plan = RefinementPlan(source_sha256="sha256:source", fail_on_unplanned_change=False)
    review = compare_refinement_integrity(source, output, review_plan)
    assert review["status"] == "review_required"
    assert all(not item["blocking"] for item in review["issues"])
