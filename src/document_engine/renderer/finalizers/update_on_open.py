from __future__ import annotations

import time
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from .base import FinalizerResult


class UpdateOnOpenFinalizer:
    name = "update_on_open"

    def available(self) -> tuple[bool, str]:
        return True, "OOXML settings writer"

    def finalize(self, docx_path: str | Path, *, timeout_seconds: int, export_pdf: bool) -> FinalizerResult:
        started = time.perf_counter()
        document = Document(str(docx_path))
        settings = document.settings.element
        values = [child for child in settings if etree.QName(child).localname == "updateFields"]
        node = values[0] if values else OxmlElement("w:updateFields")
        node.set(qn("w:val"), "true")
        if not values:
            settings.append(node)
        document.save(str(docx_path))
        return FinalizerResult(
            backend=self.name,
            status="written",
            freshness="stale_requires_open",
            available=True,
            duration_ms=round((time.perf_counter() - started) * 1000, 3),
            backend_version="ooxml-settings-v1",
            capabilities={"writes_update_fields": True, "refreshes_fields": False, "repaginates": False, "exports_pdf": False},
            warnings=[{"code": "field_results_not_refreshed", "message": "Fields are configured to update when opened in a compatible application."}],
        )
