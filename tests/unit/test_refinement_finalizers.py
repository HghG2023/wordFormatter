from __future__ import annotations

import zipfile
import json
import subprocess
from types import SimpleNamespace
from pathlib import Path

from docx import Document
from lxml import etree

from document_engine.refinement.contracts import RefinementPlan
from document_engine.renderer.finalizers.base import FinalizerResult
from document_engine.renderer.finalizers.libreoffice import LibreOfficeFinalizer
from document_engine.renderer.finalizers.selector import finalize_fields
from document_engine.renderer.finalizers.update_on_open import UpdateOnOpenFinalizer
from document_engine.renderer.finalizers.word_com import WordComFinalizer


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _document(path: Path) -> None:
    document = Document()
    document.add_paragraph("Field finalizer fixture")
    document.save(path)


def test_update_on_open_is_explicitly_stale_and_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "input.docx"
    _document(path)
    backend = UpdateOnOpenFinalizer()

    first = backend.finalize(path, timeout_seconds=10, export_pdf=False)
    second = backend.finalize(path, timeout_seconds=10, export_pdf=False)

    assert first.freshness == second.freshness == "stale_requires_open"
    with zipfile.ZipFile(path) as archive:
        root = etree.fromstring(archive.read("word/settings.xml"))
    nodes = root.findall(f".//{{{W_NS}}}updateFields")
    assert len(nodes) == 1
    assert nodes[0].get(f"{{{W_NS}}}val") == "true"


def test_require_fresh_fields_blocks_update_on_open(tmp_path: Path) -> None:
    path = tmp_path / "input.docx"
    _document(path)
    result = finalize_fields(
        path,
        {
            "backend": "update_on_open",
            "fallback": "none",
            "require_fresh_results": True,
            "timeout_seconds": 10,
            "export_pdf": False,
        },
        RefinementPlan(source_sha256="sha256:test"),
    )

    assert result["status"] == "failed"
    assert result["freshness"] == "stale_requires_open"
    assert result["error"]["code"] == "FRESH_FIELDS_REQUIRED"


def test_no_backend_can_be_audited_without_claiming_freshness(tmp_path: Path) -> None:
    path = tmp_path / "input.docx"
    _document(path)
    result = finalize_fields(
        path,
        {
            "backend": "none",
            "fallback": "none",
            "require_fresh_results": False,
            "timeout_seconds": 10,
            "export_pdf": False,
        },
        RefinementPlan(source_sha256="sha256:test"),
    )

    assert result["status"] == "skipped"
    assert result["freshness"] == "skipped"
    assert result["capabilities"]["refreshes_fields"] is False


def test_word_com_controller_success_failure_and_timeout(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "input.docx"
    _document(path)
    backend = WordComFinalizer()
    monkeypatch.setattr(backend, "available", lambda: (True, "test"))

    def success(command, **kwargs):
        result_path = Path(command[command.index("--result") + 1])
        result_path.write_text(json.dumps({"status": "fresh", "word_version": "16.0"}), encoding="utf-8")
        return SimpleNamespace(returncode=0, stderr="", stdout="")

    monkeypatch.setattr("document_engine.renderer.finalizers.word_com.subprocess.run", success)
    fresh = backend.finalize(path, timeout_seconds=10, export_pdf=False)
    assert fresh.status == fresh.freshness == "fresh"
    assert fresh.backend_version == "16.0"

    def failed(command, **kwargs):
        result_path = Path(command[command.index("--result") + 1])
        result_path.write_text(json.dumps({"status": "failed", "error_code": "TEST", "message": "failure"}), encoding="utf-8")
        return SimpleNamespace(returncode=1, stderr="diagnostic", stdout="")

    monkeypatch.setattr("document_engine.renderer.finalizers.word_com.subprocess.run", failed)
    failure = backend.finalize(path, timeout_seconds=10, export_pdf=False)
    assert failure.status == "failed" and failure.error["code"] == "TEST"
    assert failure.warnings[0]["code"] == "worker_stderr_suppressed"

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("word", 1)

    monkeypatch.setattr("document_engine.renderer.finalizers.word_com.subprocess.run", timeout)
    timed_out = backend.finalize(path, timeout_seconds=1, export_pdf=False)
    assert timed_out.error["code"] == "WORD_COM_TIMEOUT"


def test_libreoffice_controller_refresh_and_timeout(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "input.docx"
    _document(path)
    backend = LibreOfficeFinalizer()
    monkeypatch.setattr(backend, "available", lambda: (True, "soffice"))

    def success(command, **kwargs):
        if "--version" in command:
            return SimpleNamespace(returncode=0, stdout="LibreOffice test", stderr="")
        output_root = Path(command[command.index("--outdir") + 1])
        input_path = Path(command[-1])
        output_root.mkdir(parents=True, exist_ok=True)
        if "pdf" in command:
            (output_root / f"{input_path.stem}.pdf").write_bytes(b"%PDF-1.4")
        else:
            (output_root / "input.docx").write_bytes(input_path.read_bytes())
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("document_engine.renderer.finalizers.libreoffice.subprocess.run", success)
    result = backend.finalize(path, timeout_seconds=10, export_pdf=True)
    assert result.status == result.freshness == "fresh"
    assert result.pdf_path and Path(result.pdf_path).exists()

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("soffice", 1)

    monkeypatch.setattr("document_engine.renderer.finalizers.libreoffice.subprocess.run", timeout)
    timed_out = backend.finalize(path, timeout_seconds=1, export_pdf=False)
    assert timed_out.error["code"] == "LIBREOFFICE_TIMEOUT"


def test_selector_falls_back_and_records_initial_failure(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "input.docx"
    _document(path)

    class FailedWord:
        def available(self):
            return True, "test"

        def finalize(self, *args, **kwargs):
            return FinalizerResult("word_com", "failed", "failed", True, error={"code": "TEST", "message": "failure"})

    monkeypatch.setattr("document_engine.renderer.finalizers.selector.WordComFinalizer", FailedWord)
    result = finalize_fields(
        path,
        {
            "backend": "word_com",
            "fallback": "update_on_open",
            "require_fresh_results": False,
            "timeout_seconds": 10,
            "export_pdf": False,
        },
        RefinementPlan(),
    )
    assert result["selected_backend"] == "update_on_open"
    assert result["warnings"][0]["code"] == "field_backend_fallback"
