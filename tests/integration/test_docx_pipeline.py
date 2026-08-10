from pathlib import Path

from docx import Document

from document_engine.cli.main import process_one
from document_engine.recognition.llm_fallback import AIRecognitionError


def test_docx_end_to_end_pipeline(tmp_path):
    input_docx = tmp_path / "input.docx"
    doc = Document()
    doc.add_paragraph("第一章 绪论")
    doc.add_paragraph("这是正文。")
    table = doc.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "数据"
    doc.add_paragraph("表 1-1 数据表")
    doc.save(input_docx)

    output_dir = tmp_path / "result"
    result = process_one(input_docx, "examples/templates/default/template_profile.json", output_dir, mode="inplace", recognition_mode="rules")

    assert result["status"] in {"completed", "completed_with_warnings"}
    run_dir = Path(result["run_dir"])
    assert run_dir.parent == output_dir
    assert (run_dir / "raw_document.json").exists()
    assert (run_dir / "tree.json").exists()
    assert (run_dir / "render.json").exists()
    assert (run_dir / "styled.docx").exists()
    assert (run_dir / "quality_report.json").exists()


def test_timestamped_output_directories_do_not_overwrite(tmp_path):
    input_docx = tmp_path / "input.docx"
    doc = Document()
    doc.add_paragraph("第一章 绪论")
    doc.save(input_docx)

    output_dir = tmp_path / "runs"
    first = process_one(input_docx, "examples/templates/default/template_profile.json", output_dir, mode="inplace", recognition_mode="rules")
    second = process_one(input_docx, "examples/templates/default/template_profile.json", output_dir, mode="inplace", recognition_mode="rules")

    assert first["run_dir"] != second["run_dir"]
    assert Path(first["run_dir"]).exists()
    assert Path(second["run_dir"]).exists()


def test_explicit_ai_rules_failure_writes_run_result(tmp_path, monkeypatch):
    input_docx = tmp_path / "input.docx"
    doc = Document()
    doc.add_paragraph("第一章 绪论")
    doc.save(input_docx)

    def fail_ai(items):
        raise AIRecognitionError("missing key")

    monkeypatch.setattr("document_engine.recognition.recognizer.classify_with_ai", fail_ai)
    result = process_one(
        input_docx,
        "examples/templates/default/template_profile.json",
        tmp_path / "runs",
        mode="inplace",
        recognition_mode="ai_rules",
    )

    assert result["status"] == "failed"
    assert result["ai_status"]["status"] == "failed"
    run_dir = Path(result["run_dir"])
    assert (run_dir / "run_result.json").exists()
    assert (run_dir / "audit_log.json").exists()


def test_default_template_bundle_records_style_copy(tmp_path):
    input_docx = tmp_path / "input.docx"
    doc = Document()
    doc.add_paragraph("第一章 绪论")
    doc.save(input_docx)

    result = process_one(input_docx, None, tmp_path / "runs", mode="inplace", recognition_mode="rules")

    assert result["template_type"] == "json-profile"
    render_report = (Path(result["run_dir"]) / "render_report.json").read_text(encoding="utf-8")
    assert "style_copy" in render_report
    assert "skipped" in render_report
