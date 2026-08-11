from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import pytest
from docx import Document
from docx.enum.text import WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt
from lxml import etree

from document_engine.quality.field_validation import validate_fields
from document_engine.quality.refinement_integrity import compare_post_finalize_integrity
from document_engine.refinement.config import RefinementConfig
from document_engine.refinement.context import RefinementContext
from document_engine.refinement.contracts import FieldInstance, NativeWordInventory, ParagraphTextMap, RefinementPlan
from document_engine.refinement.feature_plugins import CaptionPlugin, FormulaPlugin, FrontMatterPlugin, HeaderFooterPlugin, SectionPlugin, TocPlugin
from document_engine.refinement.object_identity import ObjectRegistry
from document_engine.raw.schema import RawDocument, RawItem
from document_engine.renderer.ooxml_operations.field_ops import _field_runs
from document_engine.renderer.operation_executor import execute_operation
from document_engine.renderer.source_locator import SourceLocator
from document_engine.tree.builder import build_document_tree


ROOT = Path(__file__).resolve().parents[2]
SAMPLE_IMAGE = ROOT / "examples" / "enterprise" / "sample.png"


def _operation(name: str, identifier: str, source_ref=None, *, value=None):
    return {
        "operation": name,
        "handler": name,
        "operation_id": identifier,
        "node_id": "node",
        "source_id": source_ref.source_id if source_ref else "",
        "source_refs": [source_ref] if source_ref else [],
        "value": value or {},
        "critical": True,
        "preconditions": {},
        "expected_effects": {"field_delta": {}, "media_invariant": True, "relationship_invariant": True},
        "idempotency_key": f"idem:{identifier}",
        "origin_intent_id": f"intent:{identifier}",
    }


def test_complete_public_refinement_profile_enables_every_safe_plugin() -> None:
    config = RefinementConfig.load(ROOT / "examples" / "refinement" / "full-micro-architecture.yaml")

    assert all(config.plugin_enabled(name) for name in RefinementConfig.plugin_sections())
    assert config.style_fallbacks["enabled"] is True
    assert config.style_fallbacks["template_first"] is True
    assert config.image["paragraph_height_policy"] == "release_exact_for_inline"
    assert config.toc["page_break_before"] is True
    assert all(
        config.micro_typography["cleanup"][name]["enabled"] is False
        for name in ("spaces", "tabs", "blank_paragraphs")
    )


def test_structured_page_numbering_config_and_word_com_cap() -> None:
    config = RefinementConfig.from_dict({
        "front_matter": {
            "enabled": True,
            "components": [
                {"component_id": "cover", "section_role": "cover", "source_docx": "cover.docx", "position": "document_start"},
            ],
        },
        "section": {
            "enabled": True,
            "body_start_anchor": "src_000010",
            "page_numbering": {
                "enabled": True,
                "cover": {"component_id": "cover", "visible": False},
                "front_matter": {"format": "lowerRoman", "start": 1, "visible": True},
                "body": {"format": "decimal", "start": 1, "visible": True},
            },
        },
        "header_footer": {
            "enabled": True,
            "section_overrides": [
                {"role": "cover", "link_to_previous": False, "suppress_page_fields": True},
                {"role": "body", "link_to_previous": False},
            ],
        },
        "field_update": {"backend": "word_com", "fallback": "none", "timeout_seconds": 180},
    })
    assert config.section["page_numbering"]["body"]["start"] == 1
    assert config.image["paragraph_height_policy"] == "release_exact_for_inline"

    with pytest.raises(ValueError, match="must not exceed 180"):
        RefinementConfig.from_dict({
            "field_update": {"backend": "word_com", "fallback": "none", "timeout_seconds": 181},
        })


def test_component_toc_and_structured_sections_plan_together(tmp_path: Path) -> None:
    cover_path = tmp_path / "cover.docx"
    revision_path = tmp_path / "revision.docx"
    for path, text in ((cover_path, "Cover"), (revision_path, "Revision")):
        document = Document()
        document.add_paragraph(text)
        document.save(path)
    raw = RawDocument(document_id="regions", items=[
        RawItem("src_000001", "paragraph", text="Body start", order_index=0),
    ])
    resolved = {
        "schema_version": "resolved-decisions-v1", "request_hash": "sha256:test", "audit_log": [],
        "decisions": [{
            "source_id": "src_000001", "role": "heading.level_1", "level": 1, "confidence": 1.0,
        }],
    }
    tree = build_document_tree(resolved, raw)
    inventory = NativeWordInventory()
    registry = ObjectRegistry.build(tree, inventory)
    config = RefinementConfig.from_dict({
        "front_matter": {"enabled": True, "components": [
            {
                "component_id": "cover", "section_role": "cover", "source_docx": str(cover_path),
                "position": "document_start", "allow_sections": False,
            },
            {
                "component_id": "revision", "section_role": "front_matter", "source_docx": str(revision_path),
                "position": "before", "anchor": "src_000001", "allow_sections": False,
            },
        ]},
        "toc": {"enabled": True, "insertion_anchor": "body_start"},
        "section": {
            "enabled": True, "body_start_anchor": "src_000001",
            "page_numbering": {
                "enabled": True,
                "cover": {"component_id": "cover", "visible": False},
                "front_matter": {"format": "lowerRoman", "start": 1, "visible": True},
                "body": {"format": "decimal", "start": 1, "visible": True},
            },
        },
        "header_footer": {
            "enabled": True,
            "different_first_page": True,
            "different_odd_even": True,
            "patterns": {
                "header": {"default": "Report", "even": "Report"},
                "footer": {"default": "Page {PAGE} of {NUMPAGES}", "first": "Page {PAGE}"},
            },
            "section_overrides": [
                {"role": "cover", "link_to_previous": False, "suppress_page_fields": True},
                {"role": "front_matter", "link_to_previous": False},
                {"role": "body", "link_to_previous": False},
            ],
        },
    })
    context = RefinementContext(
        raw_document=raw, document_tree=tree, inventory=inventory, object_registry=registry,
        config=config, resolved_decisions=resolved, source_sha256="sha256:source",
        tree_hash="sha256:tree", template_hash="sha256:template", config_hash="sha256:config",
    )

    front_plan = FrontMatterPlugin().plan(context, FrontMatterPlugin().analyze(context))
    toc_plan = TocPlugin().plan(context, TocPlugin().analyze(context))
    section_plan = SectionPlugin().plan(context, SectionPlugin().analyze(context))
    header_footer_plan = HeaderFooterPlugin().plan(context, HeaderFooterPlugin().analyze(context))

    assert [intent.action for intent in front_plan.intents] == ["component.import", "component.import"]
    assert [intent.action for intent in toc_plan.intents] == ["toc.insert"]
    assert [intent.action for intent in section_plan.intents] == ["section.configure_regions"]
    assert section_plan.intents[0].expected_effects.section_delta == 2
    assert header_footer_plan.intents[0].expected_effects.field_delta == {"PAGE": 4, "NUMPAGES": 2}
    with pytest.raises(ValueError, match="conflicting index/role"):
        RefinementConfig.from_dict({
            "header_footer": {
                "enabled": True,
                "section_overrides": [{"index": 2, "role": "cover"}],
            },
        })


def test_formula_plan_hides_legacy_mathtype_section_controls_without_removing_fields() -> None:
    raw = RawDocument(document_id="mathtype-controls", items=[
        RawItem("src_000001", "paragraph", text="Chapter", order_index=0),
    ])
    resolved = {
        "schema_version": "resolved-decisions-v1", "request_hash": "sha256:test", "audit_log": [],
        "decisions": [{
            "source_id": "src_000001", "role": "heading.level_1", "level": 1, "confidence": 1.0,
        }],
    }
    tree = build_document_tree(resolved, raw)
    instruction = "MACROBUTTON MTEditEquationSection2 公式章 (下一章) 节 1"
    inventory = NativeWordInventory(fields=[
        FieldInstance(
            field_id="field:word/document.xml:000001",
            part_name="word/document.xml",
            field_type="MACROBUTTON",
            instruction=instruction,
            normalized_instruction=instruction,
            source_id="src_000001",
        ),
    ])
    context = RefinementContext(
        raw_document=raw,
        document_tree=tree,
        inventory=inventory,
        object_registry=ObjectRegistry.build(tree, inventory),
        config=RefinementConfig.from_dict({"formula": {"enabled": True}}),
        resolved_decisions=resolved,
        source_sha256="sha256:source",
        tree_hash="sha256:tree",
        template_hash="sha256:template",
        config_hash="sha256:config",
    )

    plugin = FormulaPlugin()
    plan = plugin.plan(context, plugin.analyze(context))

    assert [intent.action for intent in plan.intents] == ["field.hide_legacy_control"]
    assert plan.intents[0].value["instruction"] == instruction
    assert "field.visibility" in plan.required_capabilities


def test_hide_legacy_mathtype_control_preserves_instruction_and_is_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "mathtype-control.docx"
    document = Document()
    paragraph = document.add_paragraph("Heading")
    instruction = "MACROBUTTON MTEditEquationSection2 公式章 (下一章) 节 1"
    outer_runs = _field_runs("MACROBUTTON MTEditEquationSection2", "", None)
    argument_runs = []
    for value in ("公式章", " (", "下一章", ") ", "节", " 1"):
        run = OxmlElement("w:r")
        text = OxmlElement("w:instrText")
        text.set(qn("xml:space"), "preserve")
        text.text = value
        run.append(text)
        argument_runs.append(run)
    nested_runs = _field_runs("SEQ MathTypeSection \\* ARABIC", "3", None)
    for run in [*outer_runs[:2], *argument_runs, *nested_runs, outer_runs[-1]]:
        paragraph._p.append(run)
    document.save(path)
    locator = SourceLocator(path)
    source_ref = next(item.source_ref for item in locator.blocks.values() if item.kind == "paragraph")
    before_instruction = "".join(
        locator.document.paragraphs[0]._p.xpath(".//w:instrText/text()")
    )

    result = execute_operation(_operation(
        "field.hide_legacy_control",
        "hide-mathtype-control",
        source_ref,
        value={"instruction": instruction, "field_id": "field:word/document.xml:000001"},
    ), locator)
    reused = execute_operation(_operation(
        "field.hide_legacy_control",
        "hide-mathtype-control-again",
        source_ref,
        value={"instruction": instruction, "field_id": "field:word/document.xml:000001"},
    ), locator)

    after_instruction = "".join(
        locator.document.paragraphs[0]._p.xpath(".//w:instrText/text()")
    )
    instruction_runs = [
        (run, "".join(run.xpath(".//w:instrText/text()")))
        for run in locator.document.paragraphs[0]._p.xpath("./w:r")
        if run.xpath(".//w:instrText")
    ]
    assert result.status == "success"
    assert result.actual_value["status"] == "written"
    assert result.actual_value["matching_field_count"] == 1
    assert reused.actual_value["status"] == "reused"
    assert before_instruction == after_instruction
    assert "SEQ MathTypeSection" in after_instruction
    assert not next(run for run, text in instruction_runs if "MACROBUTTON" in text).xpath("./w:rPr/w:vanish")
    assert all(run.xpath("./w:rPr/w:vanish") for run, text in instruction_runs if text in {"公式章", " (", "下一章", ") ", "节", " 1"})
    assert not next(run for run, text in instruction_runs if "SEQ MathTypeSection" in text).xpath("./w:rPr/w:vanish")


def test_toc_before_body_and_three_section_region_handlers(tmp_path: Path) -> None:
    path = tmp_path / "regions.docx"
    document = Document()
    cover = document.add_paragraph("封面")
    document.add_paragraph("修订页")
    body_start = document.add_paragraph("正文开始", style="Heading 1")
    body = document._element.body
    bookmark_start = OxmlElement("w:bookmarkStart")
    bookmark_start.set(qn("w:id"), "91")
    bookmark_start.set(qn("w:name"), "wf_component_cover")
    bookmark_end = OxmlElement("w:bookmarkEnd")
    bookmark_end.set(qn("w:id"), "91")
    body.insert(body.index(cover._p), bookmark_start)
    body.insert(body.index(cover._p) + 1, bookmark_end)
    document.save(path)

    locator = SourceLocator(path)
    body_ref = next(
        item.source_ref for item in locator.blocks.values()
        if item.kind == "paragraph" and item.paragraph is not None and item.paragraph.text == "正文开始"
    )
    toc = execute_operation(_operation(
        "toc.insert", "toc-before", body_ref,
        value={
            "instruction": 'TOC \\o "1-3" \\h \\z \\u', "cached_result": "更新目录",
            "position": "before", "create_heading": True, "heading_text": "目录",
            "page_break_before": True,
            "style_binding": {"style_id": "Title", "style_name": "Title"},
        },
    ), locator)
    assert toc.status == "success"
    assert toc.actual_effects["paragraph_delta"] == 2
    generated_heading = next(
        paragraph for paragraph in locator.document.paragraphs
        if paragraph._p.get(qn("w:rsidR")) == "F0F0F0F5"
    )
    assert generated_heading.paragraph_format.page_break_before is True

    regions = execute_operation(_operation(
        "section.configure_regions", "regions", body_ref,
        value={
            "cover_component_id": "cover",
            "cover": {"visible": False},
            "front_matter": {"format": "lowerRoman", "start": 1, "visible": True},
            "body": {"format": "decimal", "start": 1, "visible": True},
            "break_type": "next_page",
        },
    ), locator)
    assert regions.status == "success"
    assert regions.actual_effects == {"section_delta": 2, "paragraph_delta": 0, "layout_changed": True}
    assert [item["role"] for item in regions.actual_value["sections"]] == ["cover", "front_matter", "body"]
    assert regions.actual_value["sections"][1]["page_number_format"] == "lowerRoman"
    assert regions.actual_value["sections"][2]["page_number_format"] == "decimal"
    imported_cover = next(paragraph for paragraph in locator.document.paragraphs if paragraph.text == "封面")
    assert imported_cover._p.pPr.sectPr is not None
    toc_field = next(
        paragraph for paragraph in locator.document.paragraphs
        if paragraph._p.get(qn("w:rsidR")) == "F0F0F0F1"
    )
    assert toc_field._p.pPr.sectPr is not None
    assert not any(
        paragraph._p.get(qn("w:rsidR")) in {"F0F0F0F2", "F0F0F0F6"}
        for paragraph in locator.document.paragraphs
    )


def test_cover_suppresses_only_page_fields_and_unlinks_by_role(tmp_path: Path) -> None:
    path = tmp_path / "headers.docx"
    document = Document()
    document.add_paragraph("cover")
    document.add_section()
    document.add_section()
    footer = document.sections[0].footer.paragraphs[0]
    footer.add_run("Confidential ")
    for run in _field_runs("PAGE", "1", None):
        footer._p.append(run)
    document.save(path)
    locator = SourceLocator(path)

    result = execute_operation(_operation(
        "header_footer.set_page_fields", "cover-footer",
        value={
            "link_to_previous": "preserve",
            "different_first_page": True,
            "patterns": {
                "header": {"default": "Report"},
                "footer": {"default": "Page {PAGE} of {NUMPAGES}", "first": "Page {PAGE}"},
            },
            "section_overrides": [
                {"role": "cover", "link_to_previous": False, "suppress_page_fields": True},
                {"role": "front_matter", "link_to_previous": False},
                {"role": "body", "link_to_previous": False},
            ],
        },
    ), locator)
    assert result.status == "success"
    assert result.actual_effects["field_delta"].get("PAGE", 0) <= 4
    assert result.actual_effects["field_delta"].get("NUMPAGES", 0) <= 2
    assert "Confidential" in locator.document.sections[0].footer.paragraphs[0].text
    cover_stories = (
        locator.document.sections[0].header,
        locator.document.sections[0].first_page_header,
        locator.document.sections[0].footer,
        locator.document.sections[0].first_page_footer,
    )
    assert not any(
        etree.QName(node).localname == "instrText" and any(
            token in str(node.text or "").upper() for token in ("PAGE", "NUMPAGES", "SECTIONPAGES")
        )
        for story in cover_stories for paragraph in story.paragraphs for node in paragraph._p.iter()
    )
    assert all(
        any(
            etree.QName(node).localname == "instrText" and "PAGE" in str(node.text or "").upper()
            for story in (section.footer, section.first_page_footer)
            for paragraph in story.paragraphs for node in paragraph._p.iter()
        )
        for section in locator.document.sections[1:]
    )
    assert locator.document.sections[1].footer.is_linked_to_previous is False
    assert locator.document.sections[2].footer.is_linked_to_previous is False


def test_inline_image_exact_height_is_released_but_media_is_preserved(tmp_path: Path) -> None:
    path = tmp_path / "image-height.docx"
    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run().add_picture(str(SAMPLE_IMAGE), width=Inches(1.0))
    paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    paragraph.paragraph_format.line_spacing = Pt(6)
    document.save(path)
    before_media = _media_hashes(path)
    locator = SourceLocator(path)
    figure = next(item.source_ref for item in locator.blocks.values() if item.kind == "figure_container")

    result = execute_operation(_operation(
        "image.fit", "release-height", figure,
        value={
            "max_width_inches": 6.0, "preserve_aspect_ratio": True,
            "paragraph_height_policy": "release_exact_for_inline",
        },
    ), locator)
    locator.document.save(path)
    assert result.status == "success"
    assert result.actual_value["paragraph_height"]["changed"] is True
    assert result.actual_value["paragraph_height"]["after"]["line_rule"] == "auto"
    assert _media_hashes(path) == before_media


def test_post_finalize_integrity_allows_rid_and_media_name_normalization(tmp_path: Path) -> None:
    source = tmp_path / "before.docx"
    output = tmp_path / "after.docx"
    document = Document()
    document.add_paragraph("Business text").add_run().add_picture(str(SAMPLE_IMAGE), width=Inches(1.0))
    document.save(source)
    with zipfile.ZipFile(source) as before, zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as after:
        for info in before.infolist():
            name = info.filename
            payload = before.read(name)
            if name == "word/_rels/document.xml.rels":
                payload = payload.replace(b'Id="rId9"', b'Id="rId900"').replace(b"media/image1.png", b"media/image900.png")
            elif name == "word/document.xml":
                payload = payload.replace(b'r:embed="rId9"', b'r:embed="rId900"')
            if name == "word/media/image1.png":
                name = "word/media/image900.png"
            after.writestr(name, payload)
    report = compare_post_finalize_integrity(source, output, RefinementPlan(source_sha256="sha256:source"))
    assert report["status"] == "passed"

    damaged = tmp_path / "damaged.docx"
    shutil.copy2(output, damaged)
    changed = Document(damaged)
    changed.paragraphs[0].text = "Lost business text"
    changed.save(damaged)
    damaged_report = compare_post_finalize_integrity(output, damaged, RefinementPlan(source_sha256="sha256:source"))
    assert damaged_report["status"] == "failed"
    assert "post_finalize_business_text_changed" in {item["code"] for item in damaged_report["issues"]}


def test_post_finalize_integrity_allows_toc_cache_and_default_section_normalization(tmp_path: Path) -> None:
    source = tmp_path / "toc-before.docx"
    output = tmp_path / "toc-after.docx"
    document = Document()
    toc = document.add_paragraph()
    for run in _field_runs('TOC \\o "1-3" \\h', "", None):
        toc._p.append(run)
    section = document.sections[-1]._sectPr
    break_type = OxmlElement("w:type")
    break_type.set(qn("w:val"), "nextPage")
    section.insert(0, break_type)
    columns = next(child for child in section if etree.QName(child).localname == "cols")
    columns.set(qn("w:num"), "1")
    page_number = OxmlElement("w:pgNumType")
    page_number.set(qn("w:fmt"), "decimal")
    page_number.set(qn("w:start"), "1")
    section.append(page_number)
    document.save(source)

    finalized = Document(source)
    paragraph = finalized.paragraphs[0]._p
    outer_end_run = next(
        run for run in paragraph
        if any(
            etree.QName(node).localname == "fldChar" and node.get(qn("w:fldCharType")) == "end"
            for node in run.iter()
        )
    )
    insertion_index = paragraph.index(outer_end_run)
    bookmark_start = OxmlElement("w:bookmarkStart")
    bookmark_start.set(qn("w:id"), "41")
    bookmark_start.set(qn("w:name"), "_Toc123456789")
    bookmark_end = OxmlElement("w:bookmarkEnd")
    bookmark_end.set(qn("w:id"), "41")
    cached_nodes = [bookmark_start, *_field_runs("PAGEREF _Toc123456789 \\h", "1", None), bookmark_end]
    for offset, node in enumerate(cached_nodes):
        paragraph.insert(insertion_index + offset, node)
    finalized_section = finalized.sections[-1]._sectPr
    for child in list(finalized_section):
        if etree.QName(child).localname == "type":
            finalized_section.remove(child)
    finalized_columns = next(child for child in finalized_section if etree.QName(child).localname == "cols")
    finalized_columns.attrib.pop(qn("w:num"), None)
    finalized_page_number = next(child for child in finalized_section if etree.QName(child).localname == "pgNumType")
    finalized_page_number.attrib.pop(qn("w:fmt"), None)
    finalized.save(output)

    report = compare_post_finalize_integrity(source, output, RefinementPlan(source_sha256="sha256:source"))
    assert report["status"] == "passed"
    assert report["issues"] == []


def test_fresh_caption_zero_chapter_is_a_semantic_blocker(tmp_path: Path) -> None:
    path = tmp_path / "zero-caption.docx"
    document = Document()
    paragraph = document.add_paragraph("图")
    for run in _field_runs("SEQ Figure \\s 1", "0-1", None):
        paragraph._p.append(run)
    paragraph.add_run(" 示例")
    document.save(path)
    report = validate_fields(
        path, RefinementPlan(source_sha256="sha256:source"),
        {"freshness": "fresh", "require_fresh_results": True},
    )
    assert report["status"] == "failed"
    assert "caption_number_invalid" in {item["code"] for item in report["issues"]}


def test_fresh_mathtype_control_seq_may_have_an_empty_hidden_result(tmp_path: Path) -> None:
    path = tmp_path / "mathtype-control-field.docx"
    document = Document()
    paragraph = document.add_paragraph()
    for run in _field_runs("SEQ MTEqn \\r \\h \\* MERGEFORMAT", "", None):
        paragraph._p.append(run)
    document.save(path)

    report = validate_fields(
        path,
        RefinementPlan(),
        {"freshness": "fresh", "require_fresh_results": True},
    )
    assert report["status"] == "passed"


def test_fresh_field_validation_ignores_nested_fields_in_toc_result_cache(tmp_path: Path) -> None:
    path = tmp_path / "toc-result-cache.docx"
    document = Document()
    toc_start = document.add_paragraph()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.text = ' TOC \\o "1-3" \\h '
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    toc_start.add_run()._r.extend([begin, instruction, separate])
    cached_entry = document.add_paragraph()
    for run in _field_runs("SEQ Figure \\* ARABIC", "", None):
        cached_entry._p.append(run)
    toc_end = document.add_paragraph()
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    toc_end.add_run()._r.append(end)
    document.save(path)

    report = validate_fields(
        path,
        RefinementPlan(),
        {"freshness": "fresh", "require_fresh_results": True},
    )
    assert report["status"] == "passed"


def test_bilingual_caption_plan_uses_one_seq_and_one_ref() -> None:
    raw = RawDocument(document_id="bilingual", items=[
        RawItem("src_000001", "figure_container", order_index=0),
        RawItem("src_000002", "paragraph", text="图 3-6 坐标系", order_index=1),
        RawItem("src_000003", "paragraph", text="Figure 3-3 Coordinate system", order_index=2),
    ])
    resolved = {
        "schema_version": "resolved-decisions-v1", "request_hash": "sha256:test", "audit_log": [],
        "decisions": [
            {"source_id": "src_000001", "role": "figure.container", "confidence": 1.0},
            {"source_id": "src_000002", "role": "caption.figure", "confidence": 1.0, "caption_binding": {"status": "bound", "target_source_id": "src_000001", "confidence": 1.0}},
            {"source_id": "src_000003", "role": "caption.figure", "confidence": 1.0, "caption_binding": {"status": "bound", "target_source_id": "src_000001", "confidence": 1.0}},
        ],
    }
    tree = build_document_tree(resolved, raw)
    inventory = NativeWordInventory(paragraph_maps=[
        ParagraphTextMap(
            source_id=source_id, part_name="word/document.xml", paragraph_index=index,
            visible_text=text, normalized_text=text, text_hash="sha256:text", structural_fingerprint="sha256:structure",
        )
        for index, (source_id, text) in enumerate((
            ("src_000002", "图 3-6 坐标系"), ("src_000003", "Figure 3-3 Coordinate system"),
        ))
    ])
    registry = ObjectRegistry.build(tree, inventory)
    config = RefinementConfig.from_dict({
        "caption": {"enabled": True, "profiles": {"figure": {"mode": "simple"}}},
    })
    context = RefinementContext(
        raw_document=raw, document_tree=tree, inventory=inventory, object_registry=registry,
        config=config, resolved_decisions=resolved, source_sha256="sha256:source",
        tree_hash="sha256:tree", template_hash="sha256:template", config_hash="sha256:config",
    )
    plugin = CaptionPlugin()
    plan = plugin.plan(context, plugin.analyze(context))
    field_intents = [item for item in plan.intents if item.action.startswith("field.create_")]
    assert [item.action for item in field_intents] == ["field.create_seq", "field.create_ref"]
    assert field_intents[0].expected_effects.field_delta == {"SEQ": 1}
    assert field_intents[0].expected_effects.bookmark_delta == 1
    assert field_intents[1].expected_effects.field_delta == {"REF": 1}
    assert field_intents[1].rollback_group == field_intents[0].rollback_group
    assert field_intents[0].value["cached_result"] == "3-6"
    assert field_intents[1].value["cached_result"] == "3-6"
    assert field_intents[1].preconditions["expected_text"] == "3-3"
    review = next(item for item in plan.review_items if item.code == "caption_manual_number_converged")
    assert review.blocking is False


def test_heading_number_migration_is_atomic_and_protected_fields_block(tmp_path: Path) -> None:
    safe_path = tmp_path / "safe-heading.docx"
    document = Document()
    document.add_paragraph("1 Heading", style="Heading 1")
    document.save(safe_path)
    locator = SourceLocator(safe_path)
    reference = next(item.source_ref for item in locator.blocks.values() if item.kind == "paragraph")
    operation = _operation(
        "numbering.apply_heading", "atomic-heading", reference,
        value={
            "level": 1, "scheme": "chapter_decimal", "manual_prefix_span": [0, 2],
            "manual_prefix": "1 ", "expected_number": "1",
        },
    )
    operation["text_span"] = {"start": 0, "end": 2}
    operation["preconditions"] = {"expected_text": "1 "}
    migrated = execute_operation(operation, locator)
    assert migrated.status == "success"
    assert locator.document.paragraphs[0].text == "Heading"
    assert locator.document.paragraphs[0]._p.pPr.numPr is not None

    protected_path = tmp_path / "protected-heading.docx"
    document = Document()
    paragraph = document.add_paragraph()
    for run in _field_runs("REF target", "1", None):
        paragraph._p.append(run)
    paragraph.add_run(" Heading")
    document.save(protected_path)
    protected_locator = SourceLocator(protected_path)
    protected_ref = next(item.source_ref for item in protected_locator.blocks.values() if item.kind == "paragraph")
    protected_operation = _operation(
        "numbering.apply_heading", "protected-heading", protected_ref,
        value={
            "level": 1, "scheme": "chapter_decimal", "manual_prefix_span": [0, 1],
            "manual_prefix": "1", "expected_number": "1",
        },
    )
    protected_operation["text_span"] = {"start": 0, "end": 1}
    protected_operation["preconditions"] = {"expected_text": "1"}
    blocked = execute_operation(protected_operation, protected_locator)
    assert blocked.status == "failed"
    assert protected_locator.document.paragraphs[0].text == "1 Heading"


def _media_hashes(path: Path) -> list[bytes]:
    with zipfile.ZipFile(path) as archive:
        return sorted(archive.read(name) for name in archive.namelist() if name.startswith("word/media/"))
