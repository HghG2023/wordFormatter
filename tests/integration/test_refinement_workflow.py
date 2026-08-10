from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.shared import Inches

from document_engine.contracts.job_manifest import EngineConfig
from document_engine.refinement.config import RefinementConfig
from document_engine.workflow.process import process_document


ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "examples" / "enterprise" / "input.docx"
TEMPLATE = ROOT / "examples" / "enterprise" / "template_package"


def _config() -> EngineConfig:
    # This suite intentionally exercises the full refinement surface. Engine
    # Defaults are template-first: table/image plus the conservative table-only
    # micro layer; content cleanup and character normalization stay opt-in.
    refinement = RefinementConfig.load(ROOT / "examples" / "refinement" / "company-report.yaml")
    refinement.field_update.update({"backend": "update_on_open", "fallback": "update_on_open", "require_fresh_results": False, "export_pdf": False})
    refinement.quality.update({"render_pdf": False, "visual_regression": False})
    return EngineConfig(
        recognition_mode="rules-only",
        provider_type="rule-only",
        strictness="permissive",
        refinement=refinement.to_dict(),
    )


def test_refinement_apply_sidecars_and_double_run_idempotency(tmp_path: Path) -> None:
    first = process_document(INPUT, TEMPLATE, tmp_path / "first", config=_config(), template_type="docx-bundle")
    assert first["status"] == "review_required"
    output = Path(first["output_docx"])
    assert output.exists()
    artifacts = {key: Path(value) for key, value in first["artifacts"].items()}
    for name in (
        "native_word_inventory",
        "document_refinement_plan",
        "refinement_validation_report",
        "render_execution_report",
        "field_update_report",
        "structural_integrity_report",
        "quality_report",
        "review_items",
    ):
        assert artifacts[name].exists(), name
    first_plan = json.loads(artifacts["document_refinement_plan"].read_text(encoding="utf-8"))
    assert {item["action"] for item in first_plan["intents"]} >= {"bookmark.add", "field.create_seq", "table.format", "image.fit"}
    table_by_source = {
        item["source_ids"][0]: item["intent_id"]
        for item in first_plan["intents"]
        if item["action"] == "table.format" and item["source_ids"]
    }
    micro_tables = [item for item in first_plan["intents"] if item["action"] == "micro.apply_table_profile"]
    assert micro_tables
    assert all(table_by_source[item["source_ids"][0]] in item["depends_on"] for item in micro_tables)
    field_update = json.loads(artifacts["field_update_report"].read_text(encoding="utf-8"))
    assert field_update["freshness"] == "stale_requires_open"
    assert field_update["status"] == "written"
    assert json.loads(artifacts["structural_integrity_report"].read_text(encoding="utf-8"))["status"] == "passed"

    second = process_document(output, TEMPLATE, tmp_path / "second", config=_config(), template_type="docx-bundle")
    second_plan = json.loads(Path(second["artifacts"]["document_refinement_plan"]).read_text(encoding="utf-8"))
    structural_actions = {"bookmark.add", "field.create_seq", "field.create_ref", "toc.insert", "section.wrap_landscape", "section.configure_page_numbering"}
    assert not [item for item in second_plan["intents"] if item["action"] in structural_actions]
    assert Path(second["output_docx"]).exists()


def test_ambiguous_duplicate_caption_reference_is_preserved_for_review(tmp_path: Path) -> None:
    source = tmp_path / "ambiguous.docx"
    document = Document()
    document.add_paragraph("Ambiguous reference fixture", style="Title")
    document.add_paragraph("Analysis", style="Heading 1")
    for label in ("Figure 1 First", "Figure 1 Duplicate"):
        document.add_paragraph().add_run().add_picture(str(ROOT / "examples" / "enterprise" / "sample.png"), width=Inches(1))
        document.add_paragraph(label)
    document.add_paragraph("See Figure 1 for details.")
    document.save(source)
    config = _config()
    config.refinement["mode"] = "dry_run"

    result = process_document(source, TEMPLATE, tmp_path / "ambiguous-output", config=config, template_type="docx-bundle")
    plan = json.loads(Path(result["artifacts"]["document_refinement_plan"]).read_text(encoding="utf-8"))

    assert "reference_target_not_unique" in {item["code"] for item in plan["review_items"]}
    assert not [item for item in plan["intents"] if item["action"] == "field.create_ref"]


def test_audit_only_emits_findings_without_mutation_intents(tmp_path: Path) -> None:
    config = _config()
    config.refinement["mode"] = "audit_only"

    result = process_document(INPUT, TEMPLATE, tmp_path / "audit-only", config=config, template_type="docx-bundle")
    plan = json.loads(Path(result["artifacts"]["document_refinement_plan"]).read_text(encoding="utf-8"))

    assert result["output_docx"] is None
    assert plan["status"] == "audit_only"
    assert plan["intents"] == []
    assert plan["review_items"]


def test_feature_level_write_opt_outs_are_honored(tmp_path: Path) -> None:
    config = _config()
    config.refinement["mode"] = "dry_run"
    config.refinement["caption"]["upgrade_manual"] = False
    config.refinement["cross_reference"]["replace_manual_number"] = False
    config.refinement["typography"]["auto_fix"] = False

    result = process_document(INPUT, TEMPLATE, tmp_path / "feature-opt-outs", config=config, template_type="docx-bundle")
    plan = json.loads(Path(result["artifacts"]["document_refinement_plan"]).read_text(encoding="utf-8"))
    actions = {item["action"] for item in plan["intents"]}

    assert "field.create_seq" not in actions
    assert "field.create_ref" not in actions
    assert "text.replace_span" not in actions
