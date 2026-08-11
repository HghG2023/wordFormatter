from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement

from document_engine.refinement.native_inventory import build_native_word_inventory
from document_engine.renderer.operation_executor import execute_operation
from document_engine.renderer.operation_registry import OperationRegistry, default_operation_registry
from document_engine.renderer.source_locator import SourceLocator
from document_engine.renderer.finalizers.update_on_open import UpdateOnOpenFinalizer


def _operation(name: str, operation_id: str, source_ref, *, value, span=None):
    return {
        "operation": name,
        "handler": name,
        "operation_id": operation_id,
        "node_id": "node",
        "source_id": source_ref.source_id if source_ref else "",
        "source_refs": [source_ref] if source_ref else [],
        "value": value,
        "text_span": span,
        "critical": True,
        "expected_effects": {"field_delta": {}, "media_invariant": True, "relationship_invariant": True},
        "idempotency_key": f"idem:{operation_id}",
        "origin_intent_id": f"intent:{operation_id}",
    }


def test_registry_rejects_duplicate_registration_and_exposes_handlers() -> None:
    registry = OperationRegistry()
    handler = default_operation_registry().registration("preserve_object").handler
    registry.register("test.operation", handler)
    assert "test.operation" in registry.names()
    try:
        registry.register("test.operation", handler)
    except ValueError as exc:
        assert "already registered" in str(exc)
    else:
        raise AssertionError("duplicate registration was accepted")


def test_bookmark_seq_ref_and_span_handlers_preserve_context(tmp_path: Path) -> None:
    source = tmp_path / "source.docx"
    output = tmp_path / "output.docx"
    document = Document()
    target = document.add_paragraph("系统架构")
    caption = document.add_paragraph()
    caption.add_run("图 ")
    number = caption.add_run("1-1")
    number.bold = True
    caption.add_run(" 系统架构")
    reference = document.add_paragraph()
    reference.add_run("如图 ")
    reference.add_run("1-1")
    reference.add_run(" 所示")
    document.save(source)

    locator = SourceLocator(source)
    refs = [locator.blocks[f"src_{index:06d}"].source_ref for index in range(1, 4)]
    bookmark = execute_operation(
        _operation("bookmark.add", "bookmark", refs[0], value={"name": "wf_figure_test", "bookmark_id": 9}),
        locator,
    )
    assert bookmark.status == "success" and bookmark.actual_effects["bookmark_delta"] == 1
    seq = execute_operation(
        _operation("field.create_seq", "seq", refs[1], value={"instruction": "SEQ Figure \\* ARABIC", "cached_result": "1-1"}, span={"start": 2, "end": 5}),
        locator,
    )
    ref = execute_operation(
        _operation("field.create_ref", "ref", refs[2], value={"instruction": "REF wf_figure_test \\h", "cached_result": "1-1"}, span={"start": 3, "end": 6}),
        locator,
    )
    assert seq.status == ref.status == "success"
    locator.document.save(output)

    reopened = Document(output)
    assert reopened.paragraphs[0].text == "系统架构"
    assert reopened.paragraphs[1].text == "图 1-1 系统架构"
    assert reopened.paragraphs[2].text == "如图 1-1 所示"
    inventory = build_native_word_inventory(output)
    assert [field.field_type for field in inventory.fields] == ["SEQ", "REF"]
    assert [bookmark.name for bookmark in inventory.bookmarks] == ["wf_figure_test"]
    assert reopened.paragraphs[1].runs[-1].text.endswith(" 系统架构")


def test_ref_field_after_omml_does_not_duplicate_run_suffix(tmp_path: Path) -> None:
    source = tmp_path / "ref-after-formula.docx"
    output = tmp_path / "ref-after-formula-output.docx"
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
    paragraph.add_run("see 2-1 shown.")
    document.save(source)

    locator = SourceLocator(source)
    source_ref = locator.blocks["src_000001"].source_ref
    result = execute_operation(
        _operation(
            "field.create_ref",
            "ref-after-formula",
            source_ref,
            value={"instruction": "REF wf_figure_test \\h", "cached_result": "2-1"},
            span={"start": 11, "end": 14},
        ),
        locator,
    )
    assert result.status == "success"
    locator.document.save(output)

    reopened = Document(output)
    assert reopened.paragraphs[0].text == "prefix see 2-1 shown."
    assert [field.field_type for field in build_native_word_inventory(output).fields] == ["REF"]


def test_update_on_open_reports_stale_not_fresh(tmp_path: Path) -> None:
    path = tmp_path / "fields.docx"
    Document().save(path)
    result = UpdateOnOpenFinalizer().finalize(path, timeout_seconds=5, export_pdf=False)
    assert result.status == "written"
    assert result.freshness == "stale_requires_open"
    assert result.capabilities["refreshes_fields"] is False


def test_pageref_field_operation_targets_a_stable_bookmark(tmp_path: Path) -> None:
    source = tmp_path / "pageref-source.docx"
    output = tmp_path / "pageref-output.docx"
    document = Document()
    document.add_paragraph("Section target")
    document.add_paragraph("See page 4")
    document.save(source)

    locator = SourceLocator(source)
    target_ref = locator.blocks["src_000001"].source_ref
    reference_ref = locator.blocks["src_000002"].source_ref
    bookmark = execute_operation(
        _operation(
            "bookmark.add",
            "pageref-bookmark",
            target_ref,
            value={"name": "wf_section_test", "bookmark_id": 11},
        ),
        locator,
    )
    pageref = execute_operation(
        _operation(
            "field.create_ref",
            "pageref",
            reference_ref,
            value={
                "instruction": "PAGEREF wf_section_test \\h",
                "cached_result": "4",
                "bookmark_name": "wf_section_test",
            },
            span={"start": 9, "end": 10},
        ),
        locator,
    )
    assert bookmark.status == pageref.status == "success"
    locator.document.save(output)

    reopened = Document(output)
    assert reopened.paragraphs[1].text == "See page 4"
    inventory = build_native_word_inventory(output)
    assert [field.field_type for field in inventory.fields] == ["PAGEREF"]
    assert [bookmark.name for bookmark in inventory.bookmarks] == ["wf_section_test"]


def test_identical_field_instructions_are_reused_only_at_the_same_target(tmp_path: Path) -> None:
    path = tmp_path / "repeated-seq.docx"
    document = Document()
    document.add_paragraph("Figure 1")
    document.add_paragraph("Figure 2")
    document.save(path)
    locator = SourceLocator(path)
    refs = [item.source_ref for item in locator.blocks.values() if item.kind == "paragraph"]

    def create(identifier: str, ref, cached: str):
        return execute_operation(
            _operation(
                "field.create_seq", identifier, ref,
                value={"instruction": "SEQ Figure \\* ARABIC", "cached_result": cached},
                span={"start": 7, "end": 8},
            ),
            locator,
        )

    first = create("first", refs[0], "1")
    repeated_same_target = create("first-again", refs[0], "1")
    second = create("second", refs[1], "2")
    locator.document.save(path)

    assert first.actual_value["status"] == "written"
    assert repeated_same_target.actual_value["status"] == "reused"
    assert second.actual_value["status"] == "written"
    assert [item.field_type for item in build_native_word_inventory(path).fields] == ["SEQ", "SEQ"]
