from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from lxml import etree

from document_engine.contracts.job_manifest import EngineConfig
from document_engine import __version__
from document_engine.raw.schema import RawDocument, RawItem
from document_engine.raw.extractor import extract_raw_document
from document_engine.input.docx_feature_extractor import _image_metrics
from document_engine.recognition.decision_orchestrator import build_decision_request
from document_engine.recognition.decision_resolver import resolve_decisions
from document_engine.recognition.feature_builder import build_feature_report
from document_engine.recognition.providers.rule_only import RuleOnlyDecisionProvider
from document_engine.recognition.rule_evidence import generate_rule_evidence
from document_engine.reference.engine import ReferenceEngine
from document_engine.renderer.operation_executor import execute_operation
from document_engine.tree.builder import build_document_tree
from document_engine.tree.validator import validate_document_tree
from document_engine.utils.json_io import from_json_file
from document_engine.workflow.process import process_document
from document_engine.workflow.compile import compile_workspace
from document_engine.batch.processor import process_batch
from document_engine.cli.main import main as cli_main
from document_engine.template.profile import TemplateProfile
from document_engine.template.style_binding_resolver import StyleBindingResolver
from document_engine.template.style_catalog import StyleCatalog, StyleCatalogEntry
from document_engine.tree.schema import DocumentNode, DocumentTree


def test_unrecognized_image_blob_degrades_to_unknown_metrics() -> None:
    assert _image_metrics(b"not-a-supported-image", 914400, 914400) == {
        "pixel_width": None,
        "pixel_height": None,
        "native_dpi_x": None,
        "native_dpi_y": None,
        "effective_dpi": None,
    }


def test_missing_profile_heading_uses_exact_template_catalog_style() -> None:
    tree = DocumentTree()
    tree.nodes["document"] = DocumentNode(node_id="document", node_type="document", children=["h5"])
    tree.nodes["h5"] = DocumentNode(
        node_id="h5", node_type="heading", semantic_role="heading.level_5",
        parent_id="document", source_refs=["paragraph:0"], text="Deep heading", metadata={"level": 5},
    )
    catalog = StyleCatalog(
        template_uid="tpl", template_hash="sha256:template", source_path="template.docx",
        entries=[StyleCatalogEntry(style_id="Heading5", style_name="Heading 5", style_type="paragraph")],
    )

    result = StyleBindingResolver().resolve(tree, TemplateProfile(), catalog)
    binding = result["bindings"][0]
    assert result["status"] == "valid"
    assert binding["semantic_role"] == "heading.level_5"
    assert binding["style_id"] == "Heading5"
    assert binding["binding_source"] == "template_catalog_fallback"


def _resolved_chinese_fixture():
    items = [
        RawItem("s1", "paragraph", text="1范围", order_index=0, style_features={"style_id": "Normal"}),
        RawItem("s2", "paragraph", text="3.1标准化", order_index=1, style_features={"style_id": "Normal"}),
        RawItem("s3", "paragraph", text="表1参考文件表", order_index=2, style_features={"style_id": "Normal"}),
        RawItem("s4", "table", order_index=3, content=[["a"]]),
        RawItem("s5", "figure_container", order_index=4),
        RawItem("s6", "paragraph", text="图1轨道坐标系", order_index=5, style_features={"style_id": "Normal"}),
        RawItem("s7", "paragraph", text="参见图1与图9。", order_index=6, style_features={"style_id": "Normal"}),
    ]
    raw = RawDocument(document_id="audit-regression", items=items)
    features = build_feature_report(raw)
    request = build_decision_request(raw, features, generate_rule_evidence(features))
    response = RuleOnlyDecisionProvider().decide(request)
    return raw, resolve_decisions(request, response)


def test_no_space_chinese_headings_and_captions_reach_the_semantic_tree() -> None:
    raw, resolved = _resolved_chinese_fixture()
    roles = {item["source_id"]: item["role"] for item in resolved["decisions"]}

    assert roles["s1"] == "heading.level_1"
    assert roles["s2"] == "heading.level_2"
    assert roles["s3"] == "caption.table"
    assert roles["s6"] == "caption.figure"

    tree = build_document_tree(resolved, raw)
    assert not validate_document_tree(tree)
    captions = [node for node in tree.nodes.values() if node.node_type == "caption"]
    assert len(captions) == 2
    assert all(node.metadata.get("target_node_id") for node in captions)


def test_tree_preserves_all_bilingual_caption_bindings_for_one_object() -> None:
    raw = RawDocument(
        document_id="bilingual-caption",
        items=[
            RawItem("s1", "figure_container", order_index=0),
            RawItem("s2", "paragraph", text="图 1 轨道坐标系", order_index=1),
            RawItem("s3", "paragraph", text="Figure 1 Track coordinate system", order_index=2),
        ],
    )
    resolved = {
        "schema_version": "resolved-decisions-v1",
        "request_hash": "sha256:test",
        "decisions": [
            {"source_id": "s1", "role": "figure.container", "confidence": 1.0},
            {"source_id": "s2", "role": "caption.figure", "confidence": 1.0, "caption_binding": {"status": "bound", "target_source_id": "s1", "confidence": 0.99}},
            {"source_id": "s3", "role": "caption.figure", "confidence": 1.0, "caption_binding": {"status": "bound", "target_source_id": "s1", "confidence": 0.98}},
        ],
        "audit_log": [],
    }

    tree = build_document_tree(resolved, raw)
    figure = next(node for node in tree.nodes.values() if node.node_type == "figure")
    captions = [tree.nodes[node_id] for node_id in figure.metadata["caption_node_ids"]]

    assert [node.text for node in captions] == ["图 1 轨道坐标系", "Figure 1 Track coordinate system"]
    assert figure.metadata["caption_node_id"] == captions[0].node_id
    assert [node.metadata["caption_role"] for node in captions] == ["primary", "secondary"]
    assert validate_document_tree(tree) == []


def test_references_require_one_exact_target_node() -> None:
    raw, resolved = _resolved_chinese_fixture()
    references = ReferenceEngine().detect(build_document_tree(resolved, raw))

    resolved_reference = next(item for item in references if item["identifier"] == "1")
    missing_reference = next(item for item in references if item["identifier"] == "9")
    assert resolved_reference["resolved"] is True
    assert resolved_reference["target_node_id"]
    assert missing_reference["resolved"] is False
    assert missing_reference["status"] == "unresolved"
    assert missing_reference["target_node_id"] is None


def test_image_width_and_repeating_table_header_operations_execute() -> None:
    document = Document()
    paragraph = document.add_paragraph()
    extent = OxmlElement("wp:extent")
    extent.set("cx", str(8 * 914400))
    extent.set("cy", str(4 * 914400))
    paragraph._p.append(extent)
    resize = execute_operation(
        {
            "operation_id": "resize",
            "operation": "resize_images",
            "source_refs": ["paragraph"],
            "source_id": "paragraph",
            "value": {"max_width_inches": 6.0},
        },
        {"paragraph": paragraph},
    )
    assert resize.status == "success"
    assert int(extent.get("cx")) == 6 * 914400
    assert int(extent.get("cy")) == 3 * 914400

    table = document.add_table(rows=2, cols=1)
    repeat = execute_operation(
        {
            "operation_id": "repeat",
            "operation": "repeat_table_header",
            "source_refs": ["table"],
            "source_id": "table",
            "value": True,
        },
        {"table": table},
    )
    assert repeat.status == "success"
    assert any(etree.QName(child).localname == "tblHeader" for child in table.rows[0]._tr.get_or_add_trPr())


def test_literal_heading_number_suppresses_inherited_style_numbering() -> None:
    document = Document()
    paragraph = document.add_paragraph("3.2 基础标准")

    result = execute_operation(
        {
            "operation_id": "suppress-numbering",
            "operation": "suppress_style_numbering",
            "source_refs": ["paragraph"],
            "source_id": "paragraph",
            "value": True,
        },
        {"paragraph": paragraph},
    )

    assert result.status == "success"
    num_id = paragraph._p.pPr.numPr.find(qn("w:numId"))
    assert num_id.get(qn("w:val")) == "0"
    assert paragraph.text == "3.2 基础标准"


def test_safe_direct_formatting_cleanup_yields_to_semantic_heading_style() -> None:
    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run("1 ")
    paragraph.add_run("Heading")
    paragraph.paragraph_format.space_after = Pt(12)
    paragraph.paragraph_format.first_line_indent = Pt(18)
    for run in paragraph.runs:
        run.font.name = "Calibri"
        run.font.size = Pt(25)
        run.bold = False
        run.italic = True
    numbering_properties = OxmlElement("w:numPr")
    number_id = OxmlElement("w:numId")
    number_id.set(qn("w:val"), "0")
    numbering_properties.append(number_id)
    paragraph._p.get_or_add_pPr().append(numbering_properties)

    result = execute_operation(
        {
            "operation_id": "clear-heading-format",
            "operation": "clear_direct_formatting",
            "source_refs": ["paragraph"],
            "source_id": "paragraph",
            "value": "safe",
            "metadata": {"semantic_role": "heading.level_1"},
        },
        {"paragraph": paragraph},
    )

    assert result.status == "success"
    assert paragraph.paragraph_format.space_after is None
    assert paragraph.paragraph_format.first_line_indent is None
    assert paragraph._p.pPr.numPr.find(qn("w:numId")).get(qn("w:val")) == "0"
    assert all(run.font.name is None for run in paragraph.runs)
    assert all(run.font.size is None for run in paragraph.runs)
    assert all(run.bold is None for run in paragraph.runs)
    assert all(run.italic is None for run in paragraph.runs)


def test_safe_direct_formatting_cleanup_yields_to_figure_container_style() -> None:
    document = Document()
    paragraph = document.add_paragraph()
    run = paragraph.add_run()
    paragraph.paragraph_format.space_after = Pt(12)
    paragraph.paragraph_format.first_line_indent = Pt(18)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    paragraph_mark = OxmlElement("w:rPr")
    paragraph_mark.append(OxmlElement("w:rFonts"))
    paragraph._p.get_or_add_pPr().append(paragraph_mark)
    run_properties = run._r.get_or_add_rPr()
    run_properties.append(OxmlElement("w:noProof"))
    language = OxmlElement("w:lang")
    language.set(qn("w:val"), "ja-JP")
    run_properties.append(language)

    result = execute_operation(
        {
            "operation_id": "clear-figure-format",
            "operation": "clear_direct_formatting",
            "source_refs": ["paragraph"],
            "source_id": "paragraph",
            "value": "safe",
            "metadata": {"semantic_role": "figure.container"},
        },
        {"paragraph": paragraph},
    )

    assert result.status == "success"
    assert paragraph.paragraph_format.space_after is None
    assert paragraph.paragraph_format.first_line_indent is None
    assert paragraph.alignment is None
    assert paragraph._p.pPr.find(qn("w:rPr")) is None
    assert run_properties.find(qn("w:lang")) is None
    assert run_properties.find(qn("w:noProof")) is not None


def test_feature_extraction_resolves_effective_style_formatting(tmp_path: Path) -> None:
    path = tmp_path / "style-derived-features.docx"
    document = Document()
    title_style = document.styles.add_style("VisualTitle", WD_STYLE_TYPE.PARAGRAPH)
    title_style.font.size = Pt(24)
    title_style.font.bold = True
    title_style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    body_style = document.styles.add_style("VisualBody", WD_STYLE_TYPE.PARAGRAPH)
    body_style.font.size = Pt(11)
    document.add_paragraph("Enterprise report", style=title_style)
    document.add_paragraph("Body sentence.", style=body_style)
    document.save(path)

    raw = extract_raw_document(path)
    title = raw.items[0]
    features = build_feature_report(raw)
    title_block = features["blocks"][0]

    assert title.style_features["dominant_font_size_emu"] == int(Pt(24))
    assert title.style_features["bold_ratio"] == 1.0
    assert title.layout_features["alignment"] == int(WD_ALIGN_PARAGRAPH.CENTER)
    assert title_block["font_size_ratio_to_body"] > 1.25


def test_early_input_failure_has_a_terminal_result_and_audit(tmp_path: Path) -> None:
    result = process_document(
        tmp_path / "missing.docx",
        None,
        tmp_path / "runs",
        config=EngineConfig(recognition_mode="rules-only", provider_type="rule-only"),
    )

    assert result["status"] == "blocked"
    assert result["error"]["code"] == "INPUT_DOCX_INVALID"
    result_path = Path(result["artifacts"]["run_result"])
    audit_path = Path(result["artifacts"]["audit_log"])
    assert result_path.exists()
    assert audit_path.exists()
    assert Path(result["artifacts"]["workflow_events"]).exists()
    assert Path(result["artifacts"]["failure_report"]).exists()
    entries = from_json_file(audit_path)["entries"]
    assert any(item.get("stage") == "prepare" and item.get("status") == "failed" for item in entries)
    assert any(item.get("stage") == "workflow" and item.get("status") == "failed" for item in entries)


def test_engine_config_uses_the_project_version() -> None:
    assert __version__ == "0.3.0"
    assert EngineConfig().engine_version == __version__


def test_invalid_compile_workspace_has_a_terminal_result(tmp_path: Path) -> None:
    workspace = tmp_path / "invalid-workspace"
    result = compile_workspace(workspace)

    assert result["status"] == "blocked"
    assert result["error"]["code"] == "WORKSPACE_INVALID"
    assert Path(result["artifacts"]["run_result"]).exists()
    assert Path(result["artifacts"]["audit_log"]).exists()
    assert Path(result["artifacts"]["workflow_events"]).exists()
    failure = from_json_file(result["artifacts"]["failure_report"])
    assert failure["error"]["code"] == "WORKSPACE_INVALID"
    assert failure["exception_chain"]


def test_prepare_cli_returns_a_structured_failure_exit_code(tmp_path: Path) -> None:
    workspace = tmp_path / "prepare-failure"
    exit_code = cli_main(["prepare", "--input", str(tmp_path / "missing.docx"), "--output", str(workspace)])

    assert exit_code == 4
    assert from_json_file(workspace / "run_result.json")["error"]["code"] == "INPUT_DOCX_INVALID"


def test_batch_uses_the_formal_workflow_and_only_routes_docx(tmp_path: Path, monkeypatch) -> None:
    inputs = tmp_path / "inputs"
    outputs = tmp_path / "outputs"
    inputs.mkdir()
    (inputs / "one.docx").write_bytes(b"fixture")
    (inputs / "ignored.txt").write_text("not part of the formal DOCX workflow", encoding="utf-8")
    calls = []

    def fake_process(input_path, template, output_root, **kwargs):
        calls.append((Path(input_path), kwargs["config"].recognition_mode))
        run = Path(output_root) / "one_run"
        run.mkdir(parents=True, exist_ok=True)
        result_path = run / "run_result.json"
        result_path.write_text("{}", encoding="utf-8")
        return {
            "status": "passed",
            "output_docx": str(run / "styled.docx"),
            "artifacts": {"run_result": str(result_path)},
            "template_source": {"template_uid": None},
        }

    monkeypatch.setattr("document_engine.batch.processor.process_document", fake_process)
    summary = process_batch(inputs, None, outputs)

    assert calls == [(inputs / "one.docx", "rules-only")]
    assert summary["total"] == 2
    assert summary["completed"] == 1
    assert summary["failed"] == 0
    assert summary["unsupported"] == 1
    assert next(item for item in summary["results"] if item["status"] == "unsupported")["error"]["code"] == "UNSUPPORTED_INPUT"
