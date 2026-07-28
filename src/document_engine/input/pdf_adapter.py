from __future__ import annotations

from pathlib import Path

from document_engine.raw.schema import RawDocument


class PdfAdapter:
    def extract(self, path: str | Path) -> RawDocument:
        source = Path(path)
        raw = RawDocument(source_path=str(source), source_format="pdf")
        raw.audit_log.append(
            {
                "severity": "warning",
                "code": "pdf_adapter_placeholder",
                "message": "PDF parsing interface is present; full layout extraction is planned in the roadmap.",
            }
        )
        return raw

