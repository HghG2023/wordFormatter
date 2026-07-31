from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.style import WD_STYLE_TYPE
from docx.shared import Pt
from docx.oxml import OxmlElement

from document_engine.render_tree.builder import build_render_tree
from document_engine.render_tree.validator import validate_render_tree
from document_engine.renderer.style_copy import copy_template_styles_into_docx
from document_engine.renderer.style_importer import _dependency_closure
from document_engine.template.profile import TemplateProfile
from document_engine.template_style.anchor_detector import AnchorDetector
from document_engine.template_style.anchor_mapping import StyleAnchorMapping
from document_engine.template_style.builder import build_template_anchors
from document_engine.template_style.repository import TemplateRepository, compute_sha256
from document_engine.template_style.scanner import DocxLightScanner
from document_engine.template_style.validator import AnchorValidator
from document_engine.tree.schema import DocumentNode, DocumentTree
from document_engine.contracts.decision import DecisionProviderInfo, StructureDecision, StructureDecisionResponse
from document_engine.recognition.providers.callback_provider import CallbackDecisionProvider


def _sample_template(path: Path, include_caption: bool = True) -> Path:
    document = Document()
    document.add_paragraph("[[style:heading.1]] 第一章 绪论", style="Heading 1")
    document.add_paragraph("[[style:heading.2]] 研究背景", style="Heading 2")
    document.add_paragraph("[[style:heading.3]] 研究范围", style="Heading 3")
    document.add_paragraph("[[style:paragraph.body]] 这是一段用于识别正文样式的较长文本内容。", style="Normal")
    if include_caption:
        document.add_paragraph("[[style:caption.figure]] 图 1 系统架构", style="Caption")
        document.add_paragraph("[[style:caption.table]] 表 1 指标", style="Caption")
    document.save(path)
    return path


def _complete_auto_template(path: Path) -> Path:
    document = Document()
    document.add_paragraph("Enterprise report", style="Title")
    for level in range(1, 7):
        document.add_paragraph(f"Heading level {level}", style=f"Heading {level}")
    document.add_paragraph("This is a sufficiently long body paragraph used to identify the body style.", style="Normal")
    figure_style = document.styles.add_style("AutoFigure", WD_STYLE_TYPE.PARAGRAPH)
    figure = document.add_paragraph(style=figure_style)
    figure._p.append(OxmlElement("w:drawing"))
    document.add_paragraph("Figure 1 Architecture", style="Caption")
    document.add_paragraph("Table 1 Metrics", style="Caption")
    table = document.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    table.cell(0, 0).text = "value"
    document.save(path)
    return path


def test_repository_hash_and_uid_are_stable(tmp_path):
    template = _sample_template(tmp_path / "template.docx")
    repository = TemplateRepository(tmp_path / "repo")
    sha = compute_sha256(template)

    assert sha == compute_sha256(template)
    assert repository.template_uid(sha, ["heading.1", "paragraph.body"]) == repository.template_uid(
        sha, ["paragraph.body", "heading.1"]
    )


def test_scanner_only_scans_docx_facts(tmp_path):
    template = _sample_template(tmp_path / "template.docx")
    scan = DocxLightScanner().scan(template)

    assert scan.paragraph_count >= 6
    assert scan.style_count > 0
    assert scan.paragraphs[0].style_name == "Heading 1"
    assert not hasattr(scan, "anchors")


def test_detector_finds_explicit_markers_without_writing_files(tmp_path):
    template = _sample_template(tmp_path / "template.docx")
    scan = DocxLightScanner().scan(template)
    anchors = AnchorDetector().detect(scan, ["heading.1", "paragraph.body"])

    assert anchors["heading.1"].source == "explicit_marker"
    assert anchors["paragraph.body"].style_name == "Normal"
    assert not (tmp_path / "style_anchor_mapping.json").exists()


def test_validator_does_not_mutate_mapping(tmp_path):
    template = _sample_template(tmp_path / "template.docx")
    scan = DocxLightScanner().scan(template)
    anchors = AnchorDetector().detect(scan, ["heading.1", "paragraph.body"])
    mapping = StyleAnchorMapping(
        template_uid="tpl_test",
        source_filename=template.name,
        source_sha256=compute_sha256(template),
        required_semantic_ids=["heading.1", "paragraph.body"],
        anchors=anchors,
    )
    before = mapping.to_dict()
    report = AnchorValidator().validate(mapping, scan)

    assert report["valid"] is True
    assert mapping.to_dict() == before


def test_builder_writes_repository_package_and_reuses_cache(tmp_path):
    template = _sample_template(tmp_path / "template.docx")
    repo = tmp_path / "repo"
    required = ["heading.1", "heading.2", "heading.3", "paragraph.body", "caption.figure", "caption.table"]

    first = build_template_anchors(template, repository_root=repo, required_semantic_ids=required)
    second = build_template_anchors(template, repository_root=repo, required_semantic_ids=required)

    assert first["success"] is True
    assert second["cached"] is True
    assert Path(first["mapping_path"]).exists()
    assert Path(first["validation_report_path"]).exists()


def test_builder_reports_missing_required_anchor(tmp_path):
    template = _sample_template(tmp_path / "template.docx", include_caption=False)
    result = build_template_anchors(
        template,
        repository_root=tmp_path / "repo",
        required_semantic_ids=["heading.1", "caption.figure"],
        force=True,
    )

    assert result["success"] is False
    assert result["validation_report"]["errors"][0]["code"] == "ANCHOR_REQUIRED_MISSING"


def test_default_builder_detects_complete_runtime_style_contract(tmp_path):
    template = _complete_auto_template(tmp_path / "complete.docx")
    result = build_template_anchors(template, repository_root=tmp_path / "repo", force=True)

    assert result["success"] is True
    mapping = result["mapping"]
    assert mapping.mapping_version == "3.0"
    assert mapping.anchors["document_title"].style_name == "Title"
    assert [mapping.anchors[f"heading.{level}"].style_name for level in range(1, 7)] == [f"Heading {level}" for level in range(1, 7)]
    assert mapping.anchors["paragraph.body"].style_name == "Normal"
    assert mapping.anchors["figure.container"].style_name == "AutoFigure"
    assert mapping.anchors["caption.figure"].style_name == "Caption"
    assert mapping.anchors["caption.table"].style_name == "Caption"
    assert mapping.anchors["table.default"].style_name == "Table Grid"


def test_content_first_anchors_ignore_unused_style_definitions(tmp_path):
    template = tmp_path / "content-first.docx"
    document = Document()
    actual_heading = document.styles.add_style("ActualSectionStyle", WD_STYLE_TYPE.PARAGRAPH)
    actual_body = document.styles.add_style("ActualBodyStyle", WD_STYLE_TYPE.PARAGRAPH)
    document.styles.add_style("UnusedHeadingStyle", WD_STYLE_TYPE.PARAGRAPH)
    document.styles.add_style("UnusedBodyStyle", WD_STYLE_TYPE.PARAGRAPH)
    document.add_paragraph("1范围", style=actual_heading)
    for index in range(20):
        document.add_paragraph(f"这是实际使用的正文段落 {index}，用于统计模板中的样式频率。", style=actual_body)
    document.save(template)

    result = build_template_anchors(
        template,
        repository_root=tmp_path / "repo",
        required_semantic_ids=["heading.1", "paragraph.body"],
        force=True,
    )

    assert result["success"] is True
    assert result["mapping"].anchors["heading.1"].style_name == "ActualSectionStyle"
    assert result["mapping"].anchors["paragraph.body"].style_name == "ActualBodyStyle"
    assert all("Unused" not in anchor.style_name for anchor in result["mapping"].anchors.values())


def test_large_template_sampling_keeps_full_usage_counts(tmp_path):
    template = tmp_path / "large.docx"
    document = Document()
    body = document.styles.add_style("FrequentBody", WD_STYLE_TYPE.PARAGRAPH)
    rare = document.styles.add_style("RareBody", WD_STYLE_TYPE.PARAGRAPH)
    for index in range(1000):
        document.add_paragraph(f"Paragraph {index} with enough content for deterministic sampling.", style=rare if index % 100 == 0 else body)
    document.save(template)

    scan = DocxLightScanner(full_scan_paragraph_limit=50, max_sampled_paragraphs=90).scan(template)

    assert scan.paragraph_count == 1000
    assert scan.sampled_paragraph_count == 90
    assert scan.sampling["strategy"] == "deterministic_stratified"
    assert 0 in scan.sampling["paragraph_indices"]
    assert 999 in scan.sampling["paragraph_indices"]
    assert sum(item["count"] for item in scan.paragraph_style_usage) == 1000
    assert scan.paragraph_style_usage[0]["style_name"] == "FrequentBody"
    assert scan.paragraph_style_usage[0]["count"] == 990


def test_ai_provider_classifies_sampled_template_content_with_context(tmp_path):
    template = tmp_path / "ai-template.docx"
    document = Document()
    title_style = document.styles.add_style("UsedTitle", WD_STYLE_TYPE.PARAGRAPH)
    heading_style = document.styles.add_style("UsedSection", WD_STYLE_TYPE.PARAGRAPH)
    body_style = document.styles.add_style("UsedBody", WD_STYLE_TYPE.PARAGRAPH)
    document.add_paragraph("项目交付文件", style=title_style)
    document.add_paragraph("总体范围", style=heading_style)
    document.add_paragraph("这里是模板中已经排版完成的正文示例。", style=body_style)
    document.save(template)
    observed = {}

    def decide(request):
        observed["context_windows"] = request.context_windows
        observed["blocks"] = request.blocks
        roles = {
            "项目交付文件": ("document_title", None),
            "总体范围": ("heading.level_1", 1),
            "这里是模板中已经排版完成的正文示例。": ("paragraph.normal", None),
        }
        decisions = []
        for block in request.blocks:
            role, level = roles[block["text"]]
            decisions.append(
                StructureDecision(
                    source_id=block["source_id"],
                    role=role,
                    level=level,
                    confidence=0.96,
                    reason_codes=["mock_ai_context"],
                    alternatives=[],
                )
            )
        return StructureDecisionResponse(request.request_hash, DecisionProviderInfo("mock-ai", model="fixture"), decisions)

    result = build_template_anchors(
        template,
        repository_root=tmp_path / "repo",
        required_semantic_ids=["document_title", "heading.1", "paragraph.body"],
        decision_provider=CallbackDecisionProvider(decide),
        force=True,
    )

    assert len(observed["context_windows"]) == 3
    assert all("style_id" not in block["style_features"] for block in observed["blocks"])
    assert all("style_name" not in block["style_features"] for block in observed["blocks"])
    assert all(block["style_features"]["style_token"].startswith("style_") for block in observed["blocks"])
    assert result["mapping"].anchors["document_title"].style_name == "UsedTitle"
    assert result["mapping"].anchors["heading.1"].style_name == "UsedSection"
    assert result["mapping"].anchors["paragraph.body"].style_name == "UsedBody"
    assert {anchor.source for anchor in result["mapping"].anchors.values()} == {"ai_content"}


def test_semantic_roles_are_invariant_to_misleading_style_names(tmp_path):
    template = tmp_path / "misleading-style-names.docx"
    document = Document()
    title_style = document.styles.add_style("Looks Like Caption", WD_STYLE_TYPE.PARAGRAPH)
    heading_style = document.styles.add_style("Ordinary Body", WD_STYLE_TYPE.PARAGRAPH)
    body_style = document.styles.add_style("Body Heading 6", WD_STYLE_TYPE.PARAGRAPH)
    caption_style = document.styles.add_style("DocumentTitle", WD_STYLE_TYPE.PARAGRAPH)
    title_style.font.size = Pt(24)
    title_style.font.bold = True
    heading_style.font.size = Pt(16)
    heading_style.font.bold = True
    body_style.font.size = Pt(11)
    caption_style.font.size = Pt(10.5)
    title = document.add_paragraph("企业交付报告", style=title_style)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    document.add_paragraph("1 总体范围", style=heading_style)
    document.add_paragraph("这是模板中已经排版完成的正文示例，包含完整句子并用于识别实际正文样式。", style=body_style)
    document.add_paragraph("图-1 系统架构", style=caption_style)
    document.add_paragraph("表-1 指标定义", style=caption_style)
    document.save(template)

    result = build_template_anchors(
        template,
        repository_root=tmp_path / "repo",
        required_semantic_ids=["document_title", "heading.1", "paragraph.body", "caption.figure", "caption.table"],
        force=True,
    )

    assert result["success"] is True
    anchors = result["mapping"].anchors
    assert anchors["document_title"].style_name == "Looks Like Caption"
    assert anchors["heading.1"].style_name == "Ordinary Body"
    assert anchors["paragraph.body"].style_name == "Body Heading 6"
    assert anchors["caption.figure"].style_name == "DocumentTitle"
    assert anchors["caption.table"].style_name == "DocumentTitle"


def test_default_template_registration_does_not_require_unused_roles(tmp_path):
    template = tmp_path / "body-only.docx"
    document = Document()
    actual_body = document.styles.add_style("Actual Used Paragraph", WD_STYLE_TYPE.PARAGRAPH)
    document.add_paragraph("这里只需要正文角色，因此模板中缺少标题、图片和表格样式不应阻断注册。", style=actual_body)
    document.save(template)

    result = build_template_anchors(template, repository_root=tmp_path / "repo", force=True)

    assert result["success"] is True
    assert result["mapping"].required_semantic_ids == []
    assert result["validation_report"]["coverage"]["required_total"] == 0
    assert result["mapping"].anchors["paragraph.body"].style_name == "Actual Used Paragraph"


def test_render_tree_records_semantic_id_and_anchor_style(tmp_path):
    tree = DocumentTree()
    tree.nodes["document"] = DocumentNode(node_id="document", node_type="document", children=["h1"])
    tree.nodes["h1"] = DocumentNode(
        node_id="h1",
        node_type="heading",
        parent_id="document",
        source_refs=["paragraph:0"],
        text="绪论",
        metadata={"level": 1},
    )
    template = _sample_template(tmp_path / "template.docx")
    mapping = StyleAnchorMapping(
        template_uid="tpl_test",
        source_filename="template.docx",
        source_sha256="abc",
        required_semantic_ids=["heading.1"],
        anchors=AnchorDetector().detect(DocxLightScanner().scan(template), ["heading.1"]),
    )
    render_tree = build_render_tree(tree, TemplateProfile(), anchor_mapping=mapping)

    assert render_tree.nodes["h1"].render["semantic_id"] == "heading.1"
    assert "Heading 1" in render_tree.nodes["h1"].render["style"]


def test_style_copy_fallback_returns_structured_report(tmp_path):
    template = tmp_path / "template.docx"
    target = tmp_path / "target.docx"
    doc = Document()
    doc.styles.add_style("EnterpriseBody", 1)
    doc.add_paragraph("template", style="EnterpriseBody")
    doc.save(template)
    Document().save(target)

    report = copy_template_styles_into_docx(target, template, ["EnterpriseBody,MissingStyle"])

    assert report["status"] in {"success", "partial"}
    assert "backend" in report
    assert "missing_candidates" in report
    assert "duration_seconds" in report


def test_render_tree_validation_rejects_style_role_without_binding():
    tree = DocumentTree()
    tree.nodes["document"] = DocumentNode(node_id="document", node_type="document", children=["h1"])
    tree.nodes["h1"] = DocumentNode(
        node_id="h1",
        node_type="heading",
        semantic_role="heading.level_1",
        parent_id="document",
        source_refs=["paragraph:0"],
        text="Heading",
        metadata={"level": 1},
    )
    render_tree = build_render_tree(tree, TemplateProfile(), style_bindings={"schema_version": "style-bindings-v1", "bindings": []})

    codes = {issue["code"] for issue in validate_render_tree(render_tree)}
    assert "style_binding_missing" in codes
    assert "style_apply_operation_missing" in codes


def test_style_dependency_closure_accepts_mutual_link_pairs():
    paragraph_style = OxmlElement("w:style")
    character_style = OxmlElement("w:style")
    paragraph_link = OxmlElement("w:link")
    character_link = OxmlElement("w:link")
    paragraph_link.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val", "CharacterPair")
    character_link.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val", "ParagraphPair")
    paragraph_style.append(paragraph_link)
    character_style.append(character_link)

    closure, missing = _dependency_closure(
        {"ParagraphPair": paragraph_style, "CharacterPair": character_style},
        ["ParagraphPair"],
    )

    assert set(closure) == {"ParagraphPair", "CharacterPair"}
    assert missing == []
