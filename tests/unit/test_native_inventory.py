from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from document_engine.refinement.contracts import NativeWordInventory, TextSpan
from document_engine.refinement.native_inventory import build_native_word_inventory, normalize_field_instruction


def _field_char(kind: str):
    element = OxmlElement("w:fldChar")
    element.set(qn("w:fldCharType"), kind)
    return element


def test_native_inventory_parses_nested_logical_fields_and_run_maps(tmp_path: Path) -> None:
    path = tmp_path / "nested.docx"
    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run("前缀")
    run = paragraph.add_run()
    run._r.append(_field_char("begin"))
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = " TOC   \\o \"1-3\" "
    run._r.append(instruction)
    run._r.append(_field_char("separate"))
    nested = paragraph.add_run()
    nested._r.append(_field_char("begin"))
    nested_instruction = OxmlElement("w:instrText")
    nested_instruction.text = " PAGE "
    nested._r.append(nested_instruction)
    nested._r.append(_field_char("separate"))
    paragraph.add_run("1")
    paragraph.add_run()._r.append(_field_char("end"))
    paragraph.add_run("目录项")
    paragraph.add_run()._r.append(_field_char("end"))
    document.save(path)

    inventory = build_native_word_inventory(path)
    assert inventory.counts["fields"] == 2
    assert [(item.field_type, item.depth, item.broken) for item in inventory.fields] == [("TOC", 0, False), ("PAGE", 1, False)]
    assert inventory.paragraph_maps[0].source_id == "src_000001"
    assert inventory.paragraph_maps[0].slices_for(TextSpan(0, 2))
    roundtrip = NativeWordInventory.from_dict(inventory.to_dict())
    assert len(roundtrip.fields) == 2
    assert normalize_field_instruction("  REF   target   \\h ") == "REF target \\h"


def test_native_inventory_quarantines_unclosed_field(tmp_path: Path) -> None:
    path = tmp_path / "broken.docx"
    document = Document()
    paragraph = document.add_paragraph("值")
    run = paragraph.add_run()
    run._r.append(_field_char("begin"))
    instruction = OxmlElement("w:instrText")
    instruction.text = " REF missing "
    run._r.append(instruction)
    document.save(path)

    inventory = build_native_word_inventory(path)
    assert len(inventory.fields) == 1 and inventory.fields[0].broken
    assert "missing_end" in inventory.fields[0].risk_flags
    assert any(item["code"] == "unclosed_complex_field" and item["blocking"] for item in inventory.high_risk_structures)


def test_native_inventory_accepts_complex_field_without_result_separator(tmp_path: Path) -> None:
    path = tmp_path / "no-separator.docx"
    document = Document()
    paragraph = document.add_paragraph()
    run = paragraph.add_run()
    run._r.append(_field_char("begin"))
    instruction = OxmlElement("w:instrText")
    instruction.text = " TC \\\"Heading entry\\\" \\\\l 1 "
    run._r.append(instruction)
    run._r.append(_field_char("end"))
    document.save(path)

    inventory = build_native_word_inventory(path)

    assert len(inventory.fields) == 1
    assert inventory.fields[0].field_type == "TC"
    assert inventory.fields[0].separate_index is None
    assert inventory.fields[0].broken is False
    assert "missing_separate" not in inventory.fields[0].risk_flags


def test_native_inventory_reads_enforced_protection_from_settings_part(tmp_path: Path) -> None:
    path = tmp_path / "protected.docx"
    document = Document()
    document.add_paragraph("受保护的业务文本")
    protection = OxmlElement("w:documentProtection")
    protection.set(qn("w:edit"), "readOnly")
    protection.set(qn("w:enforcement"), "1")
    document.settings.element.insert(0, protection)
    document.save(path)

    inventory = build_native_word_inventory(path)

    assert inventory.protected_document is True
    assert any(
        item["part_name"] == "word/settings.xml"
        and item["code"] == "document_protected"
        and item["blocking"]
        for item in inventory.high_risk_structures
    )
