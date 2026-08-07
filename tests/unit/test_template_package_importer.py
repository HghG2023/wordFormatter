from __future__ import annotations

import base64
import zipfile
from pathlib import Path

from docx import Document
from docx.shared import Inches
from lxml import etree
from docx.oxml.ns import qn

from document_engine.quality.content_integrity import compare_content_integrity
from document_engine.renderer.template_package_importer import import_template_package_authority


REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
PIXEL_PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="


def _theme_payload(path: Path) -> bytes:
    with zipfile.ZipFile(path) as archive:
        relationships = etree.fromstring(archive.read("word/_rels/document.xml.rels"))
        theme = next(
            item
            for item in relationships.findall(f"{{{REL_NS}}}Relationship")
            if str(item.get("Type", "")).endswith("/theme")
        )
        return archive.read(f"word/{theme.get('Target')}")


def test_template_package_controls_page_header_theme_and_preserves_body(tmp_path: Path) -> None:
    template_path = tmp_path / "template.docx"
    target_path = tmp_path / "target.docx"
    logo_path = tmp_path / "logo.png"
    logo_path.write_bytes(base64.b64decode(PIXEL_PNG))

    template = Document()
    template.sections[0].left_margin = Inches(1.25)
    template.sections[0].right_margin = Inches(1.25)
    header = template.sections[0].header
    header.paragraphs[0].text = "TEMPLATE RUNNING HEADER"
    header.paragraphs[0].add_run().add_picture(str(logo_path), width=Inches(0.1))
    template.add_paragraph("reference body")
    template.save(template_path)

    target = Document()
    target.sections[0].left_margin = Inches(0.5)
    target.sections[0].right_margin = Inches(0.5)
    target.sections[0].header.paragraphs[0].text = "SOURCE HEADER"
    target.add_paragraph("source body must survive")
    target.save(target_path)
    before = Document(target_path).paragraphs[0].text

    report = import_template_package_authority(target_path, template_path)

    assert report["status"] == "success"
    assert report["validation"]["status"] == "passed"
    output = Document(target_path)
    assert output.paragraphs[0].text == before
    assert round(output.sections[0].left_margin.inches, 2) == 1.25
    assert round(output.sections[0].right_margin.inches, 2) == 1.25
    assert "TEMPLATE RUNNING HEADER" in output.sections[0].header.paragraphs[0].text
    assert "SOURCE HEADER" not in output.sections[0].header.paragraphs[0].text
    assert _theme_payload(target_path) == _theme_payload(template_path)


def test_template_header_media_is_allowed_but_source_media_must_remain(tmp_path: Path) -> None:
    template_path = tmp_path / "template.docx"
    target_path = tmp_path / "target.docx"
    source_copy = tmp_path / "source.docx"
    pixel_path = tmp_path / "pixel.png"
    pixel_path.write_bytes(base64.b64decode(PIXEL_PNG))
    template = Document()
    template.sections[0].header.paragraphs[0].add_run().add_picture(str(pixel_path), width=Inches(0.1))
    template.save(template_path)
    target = Document()
    target.add_paragraph().add_run().add_picture(str(pixel_path), width=Inches(0.1))
    target.save(target_path)
    target.save(source_copy)

    first = import_template_package_authority(target_path, template_path)
    second = import_template_package_authority(target_path, template_path)
    integrity = compare_content_integrity(source_copy, target_path)

    assert first["status"] == second["status"] == "success"
    assert integrity["status"] == "passed"
    assert integrity["media"]["source_media_preserved"] is True
    assert integrity["media"]["added_template_media"]
    with zipfile.ZipFile(target_path) as archive:
        imported_headers = [name for name in archive.namelist() if name.startswith("word/header_template_")]
    assert imported_headers == ["word/header_template_1.xml"]


def test_theme_font_language_setting_follows_template(tmp_path: Path) -> None:
    template_path = tmp_path / "template.docx"
    target_path = tmp_path / "target.docx"
    template = Document()
    target = Document()
    template_theme_language = template.settings.element.find(qn("w:themeFontLang"))
    target_theme_language = target.settings.element.find(qn("w:themeFontLang"))
    template_theme_language.set(qn("w:eastAsia"), "zh-CN")
    target_theme_language.set(qn("w:eastAsia"), "ja-JP")
    template.save(template_path)
    target.save(target_path)

    report = import_template_package_authority(target_path, template_path)

    output = Document(target_path)
    actual = output.settings.element.find(qn("w:themeFontLang"))
    assert report["status"] == "success"
    assert "themeFontLang" in report["synchronized_settings"]
    assert actual.get(qn("w:eastAsia")) == "zh-CN"


def test_template_package_can_preserve_source_header_footer(tmp_path: Path) -> None:
    template_path = tmp_path / "template.docx"
    target_path = tmp_path / "target.docx"
    logo_path = tmp_path / "logo.png"
    logo_path.write_bytes(base64.b64decode(PIXEL_PNG))

    template = Document()
    template.sections[0].left_margin = Inches(1.25)
    template.sections[0].header.paragraphs[0].text = "TEMPLATE HEADER"
    template.sections[0].header.paragraphs[0].add_run().add_picture(str(logo_path), width=Inches(0.1))
    template.save(template_path)
    target = Document()
    target.sections[0].left_margin = Inches(0.5)
    target.sections[0].header.paragraphs[0].text = "SOURCE HEADER"
    target.add_paragraph("source body")
    target.save(target_path)

    report = import_template_package_authority(target_path, template_path, include_header_footer=False)

    output = Document(target_path)
    assert report["status"] == "success"
    assert report["header_footer_policy"] == "source_preserved"
    assert report["copied_header_footer_parts"] == []
    assert round(output.sections[0].left_margin.inches, 2) == 1.25
    assert output.sections[0].header.paragraphs[0].text == "SOURCE HEADER"
    with zipfile.ZipFile(target_path) as archive:
        assert not any(name.startswith("word/media/_wordformatter_template_header") for name in archive.namelist())
