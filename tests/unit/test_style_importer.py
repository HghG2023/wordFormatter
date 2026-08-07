from __future__ import annotations

import zipfile
from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from document_engine.input.package_inventory import sha256_file
from document_engine.renderer.style_importer import import_template_style_dependencies


def _bindings(*style_ids: str) -> dict:
    return {"bindings": [{"semantic_role": f"role.{index}", "style_id": style_id} for index, style_id in enumerate(style_ids)]}


def _style_by_id(document: Document, style_id: str):
    return next(
        style
        for style in document.styles.element
        if etree.QName(style).localname == "style" and style.get(qn("w:styleId")) == style_id
    )


def _default_ids(document: Document, style_type: str) -> list[str]:
    return [
        style.get(qn("w:styleId"))
        for style in document.styles.element
        if etree.QName(style).localname == "style"
        and style.get(qn("w:type")) == style_type
        and style.get(qn("w:default")) in {"1", "true", "on"}
    ]


def _make_cross_type_pair(template_path: Path, target_path: Path) -> None:
    template = Document()
    base = template.styles.add_style("TemplateBase", WD_STYLE_TYPE.CHARACTER)
    authority = template.styles.add_style("Authority", WD_STYLE_TYPE.CHARACTER)
    authority.base_style = base
    template.add_paragraph("template")
    template.save(template_path)

    target = Document()
    authority = target.styles.add_style("Authority", WD_STYLE_TYPE.PARAGRAPH)
    authority.font.bold = True
    legacy_default = target.styles.add_style("LegacyBody", WD_STYLE_TYPE.PARAGRAPH)
    legacy_default._element.set(qn("w:default"), "1")
    target.add_paragraph("target")
    target.save(target_path)


def _append_num_id(style) -> None:
    p_pr = OxmlElement("w:pPr")
    num_pr = OxmlElement("w:numPr")
    num_id = OxmlElement("w:numId")
    num_id.set(qn("w:val"), "1")
    num_pr.append(num_id)
    p_pr.append(num_pr)
    style._element.append(p_pr)


def _numbering_elements(document: Document, local_name: str) -> list:
    return [element for element in document.part.numbering_part.element if etree.QName(element).localname == local_name]


def _canonical_document_xml(path: Path) -> bytes:
    with zipfile.ZipFile(path) as archive:
        root = etree.fromstring(archive.read("word/document.xml"))
    return etree.tostring(root, method="c14n", exclusive=True, with_comments=False)


def test_template_owned_style_replaces_in_place_and_demotes_extra_default(tmp_path: Path) -> None:
    template_path = tmp_path / "template.docx"
    target_path = tmp_path / "target.docx"
    _make_cross_type_pair(template_path, target_path)
    before_document_xml = _canonical_document_xml(target_path)
    before_document = Document(target_path)
    authority_position = before_document.styles.element.index(_style_by_id(before_document, "Authority"))

    report = import_template_style_dependencies(target_path, template_path, _bindings("Authority"))

    assert report["schema_version"] == "style-import-report-v2"
    assert report["status"] == "success"
    assert report["conflict_policy"] == "replace-template-owned"
    assert "Authority" in report["replaced_style_ids"]
    assert "TemplateBase" in report["imported_style_ids"]
    assert report["demoted_default_style_ids"] == ["LegacyBody"]
    assert report["replacements"][0]["old"]["style_type"] == "paragraph"
    assert report["replacements"][0]["new"]["style_type"] == "character"
    output = Document(target_path)
    assert _style_by_id(output, "Authority").get(qn("w:type")) == "character"
    assert output.styles.element.index(_style_by_id(output, "Authority")) == authority_position
    assert _canonical_document_xml(target_path) == before_document_xml
    for style_type in ("paragraph", "character", "table", "numbering"):
        assert len(_default_ids(output, style_type)) == 1


def test_block_policy_preserves_conflicting_target_byte_for_byte(tmp_path: Path) -> None:
    template_path = tmp_path / "template.docx"
    target_path = tmp_path / "target.docx"
    _make_cross_type_pair(template_path, target_path)
    before = sha256_file(target_path)

    report = import_template_style_dependencies(
        target_path,
        template_path,
        _bindings("Authority"),
        conflict_policy="block",
    )

    assert report["status"] == "blocked"
    assert any(item["code"] == "style_id_conflict" for item in report["conflicts"])
    assert sha256_file(target_path) == before


def test_missing_dependency_blocks_before_writing(tmp_path: Path) -> None:
    template_path = tmp_path / "template.docx"
    target_path = tmp_path / "target.docx"
    template = Document()
    authority = template.styles.add_style("Authority", WD_STYLE_TYPE.PARAGRAPH)
    based_on = OxmlElement("w:basedOn")
    based_on.set(qn("w:val"), "MissingTemplateDependency")
    authority._element.insert(1, based_on)
    template.save(template_path)
    Document().save(target_path)
    before = sha256_file(target_path)

    report = import_template_style_dependencies(target_path, template_path, _bindings("Authority"))

    assert report["status"] == "blocked"
    assert "styleId:MissingTemplateDependency" in report["missing_dependencies"]
    assert sha256_file(target_path) == before


def test_numbering_ids_and_abstract_ids_are_stably_replaced(tmp_path: Path) -> None:
    template_path = tmp_path / "template.docx"
    target_path = tmp_path / "target.docx"
    template = Document()
    template_style = template.styles.add_style("NumberedAuthority", WD_STYLE_TYPE.PARAGRAPH)
    _append_num_id(template_style)
    template.save(template_path)

    target = Document()
    target_style = target.styles.add_style("NumberedAuthority", WD_STYLE_TYPE.PARAGRAPH)
    _append_num_id(target_style)
    target_num = next(item for item in _numbering_elements(target, "num") if item.get(qn("w:numId")) == "1")
    abstract_ref = next(child for child in target_num if etree.QName(child).localname == "abstractNumId")
    template_num = next(item for item in _numbering_elements(template, "num") if item.get(qn("w:numId")) == "1")
    template_abstract_id = next(child for child in template_num if etree.QName(child).localname == "abstractNumId").get(qn("w:val"))
    target_abstract = next(
        item for item in _numbering_elements(target, "abstractNum") if item.get(qn("w:abstractNumId")) == template_abstract_id
    )
    nsid = next(child for child in target_abstract if etree.QName(child).localname == "nsid")
    nsid.set(qn("w:val"), "DEADBEEF")
    abstract_ref.set(qn("w:val"), "7")
    target.save(target_path)

    report = import_template_style_dependencies(target_path, template_path, _bindings("NumberedAuthority"))

    assert report["status"] == "success"
    assert report["numbering"]["replaced_num_ids"] == ["1"]
    assert report["numbering"]["replaced_abstract_num_ids"] == [template_abstract_id]
    assert report["validation"]["status"] == "passed"


def test_second_import_is_idempotent_and_does_not_grow_parts(tmp_path: Path) -> None:
    template_path = tmp_path / "template.docx"
    target_path = tmp_path / "target.docx"
    _make_cross_type_pair(template_path, target_path)
    first = import_template_style_dependencies(target_path, template_path, _bindings("Authority"))
    after_first = Document(target_path)
    style_count = len(list(after_first.styles.element))
    numbering_count = len(list(after_first.part.numbering_part.element))

    second = import_template_style_dependencies(target_path, template_path, _bindings("Authority"))
    after_second = Document(target_path)

    assert first["status"] == second["status"] == "success"
    assert second["imported_style_ids"] == []
    assert second["replaced_style_ids"] == []
    assert second["demoted_default_style_ids"] == []
    assert "Authority" in second["reused_style_ids"]
    assert len(list(after_second.styles.element)) == style_count
    assert len(list(after_second.part.numbering_part.element)) == numbering_count


def test_template_doc_defaults_replace_target_defaults(tmp_path: Path) -> None:
    template_path = tmp_path / "template.docx"
    target_path = tmp_path / "target.docx"
    template = Document()
    target = Document()
    template_default = next(child for child in template.styles.element if etree.QName(child).localname == "docDefaults")
    target_default = next(child for child in target.styles.element if etree.QName(child).localname == "docDefaults")
    template_default.find(qn("w:pPrDefault")).find(qn("w:pPr")).append(OxmlElement("w:keepLines"))
    target_default.find(qn("w:rPrDefault")).find(qn("w:rPr")).append(OxmlElement("w:b"))
    template.save(template_path)
    target.save(target_path)

    report = import_template_style_dependencies(target_path, template_path, _bindings("Normal"))

    output = Document(target_path)
    output_default = next(child for child in output.styles.element if etree.QName(child).localname == "docDefaults")
    assert report["status"] == "success"
    assert report["doc_defaults"]["action"] == "replaced"
    assert output_default.find(".//" + qn("w:keepLines")) is not None
    assert output_default.find(".//" + qn("w:b")) is None


def test_styles_used_by_template_header_are_imported_as_actual_dependencies(tmp_path: Path) -> None:
    template_path = tmp_path / "template.docx"
    target_path = tmp_path / "target.docx"
    template = Document()
    header_authority = template.styles.add_style("HeaderAuthority", WD_STYLE_TYPE.PARAGRAPH)
    header_authority.font.bold = True
    template.sections[0].header.paragraphs[0].style = header_authority
    template.save(template_path)
    target = Document()
    target.save(target_path)

    report = import_template_style_dependencies(target_path, template_path, _bindings("Normal"))

    output = Document(target_path)
    assert report["status"] == "success"
    assert header_authority.style_id in report["furniture_style_ids"]
    assert _style_by_id(output, header_authority.style_id) is not None


def test_conflicting_source_style_name_is_renamed_without_changing_its_id(tmp_path: Path) -> None:
    template_path = tmp_path / "template.docx"
    target_path = tmp_path / "target.docx"
    template = Document()
    template.save(template_path)
    target = Document()
    source_title = target.styles.add_style("SourceTitle", WD_STYLE_TYPE.PARAGRAPH)
    source_title._element.find(qn("w:name")).set(qn("w:val"), "Title")
    target.add_paragraph("legacy", style=source_title)
    target.save(target_path)

    report = import_template_style_dependencies(target_path, template_path, _bindings("Title"))

    output = Document(target_path)
    assert report["status"] == "success"
    assert report["renamed_conflicting_styles"] == [
        {
            "template_style_id": "Title",
            "target_style_id": source_title.style_id,
            "old_name": "Title",
            "new_name": f"Source Title [{source_title.style_id}]",
        }
    ]
    assert _style_by_id(output, source_title.style_id).find(qn("w:name")).get(qn("w:val")) == f"Source Title [{source_title.style_id}]"
    assert output.paragraphs[0].style.style_id == source_title.style_id
