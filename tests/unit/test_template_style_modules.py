from pathlib import Path

from docx import Document

from document_engine.render_tree.builder import build_render_tree
from document_engine.renderer.style_copy import copy_template_styles_into_docx
from document_engine.template.profile import TemplateProfile
from document_engine.template_style.anchor_detector import AnchorDetector
from document_engine.template_style.anchor_mapping import StyleAnchorMapping
from document_engine.template_style.builder import build_template_anchors
from document_engine.template_style.repository import TemplateRepository, compute_sha256
from document_engine.template_style.scanner import DocxLightScanner
from document_engine.template_style.validator import AnchorValidator
from document_engine.tree.schema import DocumentNode, DocumentTree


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
