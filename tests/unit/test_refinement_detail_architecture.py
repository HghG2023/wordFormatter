from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from docx import Document
from docx.oxml.ns import qn
from lxml import etree

from document_engine.input.package_inventory import inspect_docx_package
from document_engine.quality.refinement_integrity import compare_refinement_integrity
from document_engine.refinement.config import RefinementConfig
from document_engine.refinement.contracts import ExpectedEffects, FeatureFindings, RefinementIntent, RefinementPlan, TextSpan
from document_engine.refinement.feature_plugins import (
    CrossReferencePlugin,
    TechnicalContentPlugin,
    _PAGE_REFERENCE_PATTERNS,
    default_plugins,
)
from document_engine.refinement.micro_typography.profiles.defaults import default_micro_typography_config
from document_engine.renderer.fallback_styles import ensure_configured_fallback_styles
from document_engine.renderer.operation_executor import execute_operation
from document_engine.renderer.source_locator import SourceLocator
from document_engine.template.profile import TemplateProfile
from document_engine.template.style_binding_resolver import StyleBindingResolver
from document_engine.template.style_catalog import StyleCatalog, StyleCatalogEntry
from document_engine.tree.schema import DocumentNode, DocumentTree


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
ROOT = Path(__file__).resolve().parents[2]


def _operation(name: str, identifier: str, source_ref=None, *, value=None, span=None):
    return {
        "operation": name,
        "handler": name,
        "operation_id": identifier,
        "node_id": "node",
        "source_id": source_ref.source_id if source_ref else "",
        "source_refs": [source_ref] if source_ref else [],
        "value": value or {},
        "text_span": span,
        "critical": True,
        "preconditions": {},
        "expected_effects": {"field_delta": {}, "media_invariant": True, "relationship_invariant": True},
        "idempotency_key": f"idem:{identifier}",
        "origin_intent_id": f"intent:{identifier}",
    }


def test_detailed_defaults_and_custom_table_preset_resolve_to_micro_profile() -> None:
    config = RefinementConfig.from_dict({
        "table": {
            "preset": "legal_grid",
            "presets": {
                "legal_grid": {
                    "border_preset": "grid",
                    "horizontal_alignment": "left",
                    "font_size_pt": 9,
                    "header": {"bold": True, "bold_once": True, "max_cell_characters": 36},
                }
            },
        },
        "micro_typography": {"table_defaults": {"line_spacing": 1.15}},
    })

    assert set(config.caption["profiles"]) == {"figure", "table", "formula"}
    assert len(config.heading_numbering["fallback"]["levels"]) == 9
    assert len(config.toc["level_style_roles"]) == 9
    assert len(config.style_fallbacks["styles"]) >= 19
    assert config.table["preset"] == "legal_grid"
    assert config.micro_typography["table_defaults"]["preset"] == "custom"
    assert config.micro_typography["table_defaults"]["border_preset"] == "grid"
    assert config.micro_typography["table_defaults"]["font_size_pt"] == 9
    assert config.micro_typography["table_defaults"]["line_spacing"] == 1.15
    assert RefinementConfig.from_dict({"table": {"border_preset": "grid"}}).micro_typography["table_defaults"]["border_preset"] == "grid"
    explicit_micro = RefinementConfig.from_dict({
        "table": {"preset": "three_line"},
        "micro_typography": {"table_defaults": {"preset": "academic"}},
    })
    assert explicit_micro.micro_typography["table_defaults"]["preset"] == "academic"
    assert explicit_micro.micro_typography["table_defaults"]["border_preset"] == "preserve"
    letter = RefinementConfig.from_dict({"section": {"page_setup": {"paper": "Letter"}}})
    assert (letter.section["page_setup"]["width_twips"], letter.section["page_setup"]["height_twips"]) == (12240, 15840)


def test_full_micro_architecture_selects_every_registered_feature_safely() -> None:
    config = RefinementConfig.load(ROOT / "examples" / "refinement" / "full-micro-architecture.yaml", strict=True)
    plugin_names = {plugin.name for plugin in default_plugins() if plugin.name != "object_identity"}

    assert set(config.plugin_sections()) == plugin_names
    assert all(config.plugin_enabled(name) for name in config.plugin_sections())
    assert config.native_inventory == {
        "scan_headers_footers": True,
        "scan_footnotes_endnotes": True,
        "reject_broken_nested_fields": True,
    }
    assert config.technical_content["units"]["font"]
    assert "technical_units" in config.micro_typography["language_profiles"]
    assert "technical_symbols" in config.micro_typography["language_profiles"]
    assert config.style_fallbacks["enabled"] is True
    assert config.style_fallbacks["template_first"] is True
    # Destructive text cleanup stays deliberately off; capability coverage is
    # not permission to rewrite business content.
    assert all(not config.micro_typography["cleanup"][name]["enabled"] for name in ("spaces", "tabs", "blank_paragraphs"))
    assert config.micro_typography["table_defaults"]["cleanup"]["enabled"] is False


def test_technical_content_code_fallback_works_without_paragraph_types_plugin() -> None:
    config = RefinementConfig.from_dict({
        "paragraph_types": {"enabled": False},
        "technical_content": {"enabled": True, "code": {"enabled": True}},
    })
    tree = DocumentTree(nodes={
        "document": DocumentNode(node_id="document", node_type="document", children=["code"]),
        "code": DocumentNode(
            node_id="code",
            node_type="paragraph",
            semantic_role="paragraph.code",
            parent_id="document",
            source_refs=["src_000001"],
            text="print('safe')",
        ),
    })
    context = SimpleNamespace(config=config, document_tree=tree)
    plugin = TechnicalContentPlugin()

    findings = plugin.analyze(context)
    plan = plugin.plan(context, findings)

    assert len(plan.intents) == 1
    assert plan.intents[0].action == "paragraph.format_semantic"
    assert plan.intents[0].value["semantic_role"] == "paragraph.code"


def test_pageref_patterns_and_plan_emit_native_pageref() -> None:
    chinese = next(match for pattern in _PAGE_REFERENCE_PATTERNS if (match := pattern.search("如图3-2所示，见第12页")))
    english = next(match for pattern in _PAGE_REFERENCE_PATTERNS if (match := pattern.search("Figure 3-2 on page 12")))
    assert (chinese.group("number"), chinese.group("page")) == ("3-2", "12")
    assert (english.group("number"), english.group("page")) == ("3-2", "12")
    context = SimpleNamespace(config=SimpleNamespace(cross_reference={"hyperlink": True}))
    findings = FeatureFindings("cross_reference", facts=[{
        "node_id": "p1", "source_id": "src_000001", "target_object_id": "figure:1",
        "bookmark_name": "wf_figure_1", "kind": "figure", "field_type": "PAGEREF",
        "start": 12, "end": 14, "cached_result": "12",
    }])
    intent = CrossReferencePlugin().plan(context, findings).intents[0]
    assert intent.action == "field.create_pageref"
    assert intent.value["instruction"] == "PAGEREF wf_figure_1 \\h"
    assert intent.expected_effects.field_delta == {"PAGEREF": 1}


def test_configured_fallback_style_is_materialized_only_when_missing() -> None:
    document = Document()
    binding = {
        "bindings": [{
            "semantic_role": "toc.level_1",
            "style_id": "WFTOC1",
            "style_name": "WF TOC 1",
            "style_type": "paragraph",
            "binding_source": "configured_fallback",
            "fallback_style": {
                "style_id": "WFTOC1",
                "style_name": "WF TOC 1",
                "style_type": "paragraph",
                "based_on": "Normal",
                "font": {"fonts": {"ascii": "Times New Roman", "eastAsia": "宋体"}, "size_pt": 10.5},
                "paragraph": {"left_indent_pt": 18, "tab_stop_pt": 414, "tab_leader": "dot"},
            },
        }]
    }

    first = ensure_configured_fallback_styles(document, binding)
    second = ensure_configured_fallback_styles(document, binding)

    assert first["generated"] == ["WFTOC1"]
    assert second["reused"] == ["WFTOC1"]
    style = next(item for item in document.styles if item.style_id == "WFTOC1")
    assert style.font.size.pt == 10.5
    assert style.paragraph_format.left_indent.pt == 18
    assert style._element.find(f".//{W}tabs") is not None


def test_template_exact_fallback_identity_wins_before_config_materialization() -> None:
    tree = DocumentTree()
    tree.nodes["document"] = DocumentNode(node_id="document", node_type="document")
    catalog = StyleCatalog(
        template_uid="tpl", template_hash="sha256:template", source_path="template.docx",
        entries=[StyleCatalogEntry(style_id="TOC1", style_name="TOC 1", style_type="paragraph")],
    )
    fallback = {
        "toc.level_1": {
            "style_id": "TOC1", "style_name": "TOC 1", "style_type": "paragraph",
            "font": {}, "paragraph": {},
        }
    }

    template_result = StyleBindingResolver().resolve(
        tree, TemplateProfile(), catalog, required_roles=["toc.level_1"], fallback_styles=fallback,
    )
    configured_result = StyleBindingResolver().resolve(
        tree, TemplateProfile(), StyleCatalog("tpl", "sha256:template", "template.docx"),
        required_roles=["toc.level_1"], fallback_styles=fallback,
    )

    assert template_result["bindings"][0]["binding_source"] == "template_catalog_fallback"
    assert "fallback_style" not in template_result["bindings"][0]
    assert configured_result["bindings"][0]["binding_source"] == "configured_fallback"


def test_three_line_table_profile_writes_native_borders(tmp_path: Path) -> None:
    path = tmp_path / "table.docx"
    document = Document()
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Metric"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Latency"
    table.cell(1, 1).text = "10 ms"
    document.save(path)
    locator = SourceLocator(path)
    table_ref = next(item.source_ref for item in locator.blocks.values() if item.kind == "table")
    profile = default_micro_typography_config()["table_defaults"]
    profile.update({"enabled": True, "preset": "three_line", "border_preset": "three_line", "header_rows": 1})

    result = execute_operation(
        _operation("micro.apply_table_profile", "three-line", table_ref, value={"profile": profile}),
        locator,
    )

    assert result.status == "success"
    borders = locator.document.tables[0]._tbl.tblPr.find(f"{W}tblBorders")
    assert borders.find(f"{W}top").get(qn("w:val")) == "single"
    assert borders.find(f"{W}insideV").get(qn("w:val")) == "nil"
    header_bottom = locator.document.tables[0].cell(0, 0)._tc.find(f".//{W}bottom")
    assert header_bottom is not None and header_bottom.get(qn("w:val")) == "single"


def test_compound_caption_number_owns_bookmark_and_is_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "caption.docx"
    document = Document()
    document.add_paragraph("图 3-2 系统架构")
    document.save(path)
    locator = SourceLocator(path)
    source_ref = locator.blocks["src_000001"].source_ref
    value = {
        "bookmark_name": "wf_figure_3_2",
        "components": [
            {"instruction": "STYLEREF 1 \\s", "cached_result": "3"},
            {"text": "-"},
            {"instruction": "SEQ Figure \\* ARABIC \\s 1", "cached_result": "2"},
        ],
    }
    operation = _operation("field.create_seq", "caption", source_ref, value=value, span={"start": 2, "end": 5})
    operation["preconditions"] = {"expected_text": "3-2"}

    first = execute_operation(operation, locator)
    second = execute_operation({**operation, "operation_id": "caption-again"}, locator)

    assert first.actual_effects["field_delta"] == {"STYLEREF": 1, "SEQ": 1}
    assert first.actual_effects["bookmark_delta"] == 1
    assert second.actual_value["status"] == "reused"
    assert locator.document.paragraphs[0].text == "图 3-2 系统架构"
    bookmark = locator.document._element.find(f".//{W}bookmarkStart")
    assert bookmark is not None and bookmark.get(qn("w:name")) == "wf_figure_3_2"


def test_page_setup_section_break_and_header_footer_patterns(tmp_path: Path) -> None:
    path = tmp_path / "sections.docx"
    document = Document()
    document.add_paragraph("目录")
    document.add_paragraph("正文")
    document.save(path)
    locator = SourceLocator(path)
    body_ref = locator.blocks["src_000002"].source_ref

    setup = execute_operation(_operation(
        "section.apply_page_setup", "page-setup", value={
            "apply_to": "all", "orientation": "portrait", "width_twips": 11906,
            "height_twips": 16838, "margin_top_twips": 1200, "margin_bottom_twips": 1200,
            "margin_left_twips": 1600, "margin_right_twips": 1600,
            "header_distance_twips": 600, "footer_distance_twips": 600,
            "gutter_twips": 120, "columns": 1,
        },
    ), locator)
    section = execute_operation(_operation(
        "section.insert_break", "body-break", body_ref,
        value={"position": "before", "type": "next_page", "page_number": {"format": "decimal", "start": 1}},
    ), locator)
    header_footer_value = {
        "different_first_page": True,
        "different_odd_even": True,
        "replace_content": True,
        "patterns": {
            "header": {"default": "{STYLEREF:Heading 1}", "even": "项目报告（偶数页）"},
            "footer": {"default": "第 {PAGE} 页 / 共 {NUMPAGES} 页", "first": "第 {PAGE} 页"},
        },
    }
    header = execute_operation(_operation(
        "header_footer.set_page_fields", "headers", value=header_footer_value,
    ), locator)
    header_again = execute_operation(_operation(
        "header_footer.set_page_fields", "headers-again", value=header_footer_value,
    ), locator)

    assert setup.status == section.status == header.status == "success"
    assert section.actual_effects == {"section_delta": 1, "paragraph_delta": 1}
    assert header.actual_effects["field_delta"] == {"STYLEREF": 1, "PAGE": 2, "NUMPAGES": 1}
    assert header_again.actual_value["sections_reused"] >= 4
    assert locator.document.settings.odd_and_even_pages_header_footer is True
    section_nodes = [node for node in locator.document._element.iter() if etree.QName(node).localname == "sectPr"]
    assert len(section_nodes) == 2
    margin = section_nodes[-1].find(f"{W}pgMar")
    assert margin.get(qn("w:left")) == "1600" and margin.get(qn("w:gutter")) == "120"


def test_component_import_is_idempotent_and_inside_declared_integrity_budget(tmp_path: Path) -> None:
    source = tmp_path / "source.docx"
    component = tmp_path / "cover.docx"
    output = tmp_path / "output.docx"
    base = Document()
    base.add_paragraph("正文内容")
    base.save(source)
    cover = Document()
    cover.add_paragraph("受控封面")
    table = cover.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "文档编号 A-01"
    cover.save(component)
    package = inspect_docx_package(component)
    locator = SourceLocator(source)
    value = {
        "source_docx": str(component), "position": "document_start",
        "component_source_sha256": package["source_sha256"],
    }
    first = execute_operation(_operation("component.import", "cover", value=value), locator)
    second = execute_operation(_operation("component.import", "cover-again", value=value), locator)
    locator.document.save(output)

    assert first.actual_effects["paragraph_delta"] == 1
    assert first.actual_effects["table_delta"] == 1
    assert first.actual_effects["bookmark_delta"] == 1
    assert second.actual_value["status"] == "reused"
    intent = RefinementIntent(
        intent_id="intent_component", plugin="front_matter", action="component.import",
        domain="component", target_object_id="component:cover", source_ids=[], anchor="inside",
        text_span=None, depends_on=[], preconditions={},
        expected_effects=ExpectedEffects(paragraph_delta=1, table_delta=1, bookmark_delta=1, relationship_changes=["component_import"]),
        risk="medium", on_failure="rollback_group", idempotency_key="idem:component",
        rollback_group="rg:component", rule_id="front_matter.component.v1", confidence=1.0,
        reason="test component", value=value,
    )
    plan = RefinementPlan(intents=[intent], fail_on_unplanned_change=True)
    integrity = compare_refinement_integrity(source, output, plan)

    assert integrity["status"] == "passed"
    assert Document(output).paragraphs[-1].text == "正文内容"
