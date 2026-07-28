from __future__ import annotations

import os
from pathlib import Path

import pytest
from docx import Document

from document_engine.renderer.finalizers.word_com import WordComFinalizer


@pytest.mark.windows_word
def test_real_word_com_refresh_smoke(tmp_path: Path) -> None:
    if os.getenv("WORDFORMATTER_RUN_WORD_COM_TESTS") != "1":
        pytest.skip("Set WORDFORMATTER_RUN_WORD_COM_TESTS=1 on a Word-enabled interactive Windows runner.")
    backend = WordComFinalizer()
    available, reason = backend.available()
    if not available:
        pytest.skip(reason)
    path = tmp_path / "word-com-smoke.docx"
    document = Document()
    document.add_paragraph("Word COM finalizer smoke test")
    document.save(path)

    result = backend.finalize(path, timeout_seconds=120, export_pdf=True)

    assert result.status == "fresh", result.error
    assert result.freshness == "fresh"
    assert result.pdf_path and Path(result.pdf_path).exists()
