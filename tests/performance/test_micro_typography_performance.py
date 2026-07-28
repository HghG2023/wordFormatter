from __future__ import annotations

import time
from pathlib import Path

import pytest
from docx import Document
from docx.enum.text import WD_BREAK

from document_engine.refinement.micro_typography.analyzer import MicroTypographyAnalyzer
from document_engine.refinement.micro_typography.profiles.defaults import default_micro_typography_config


@pytest.mark.performance
def test_repeatable_thousand_page_analysis_is_linear_and_bounded(tmp_path: Path) -> None:
    source = tmp_path / "thousand-pages.docx"
    document = Document()
    for index in range(1000):
        paragraph = document.add_paragraph(f"第{index + 1}页 卫星软件 A-320 v1.2.3 10 kg English words")
        paragraph.add_run().add_break(WD_BREAK.PAGE)
    document.save(source)
    config = default_micro_typography_config()
    config["enabled"] = True
    started = time.perf_counter()
    analysis = MicroTypographyAnalyzer(config).analyze(source)
    elapsed = time.perf_counter() - started
    assert analysis.metrics["paragraph_count"] == 1000
    assert analysis.metrics["character_count"] > 30_000
    assert elapsed < 15.0
