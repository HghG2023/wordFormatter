from __future__ import annotations

from pathlib import Path

from document_engine.input.docx_adapter import DocxAdapter
from document_engine.input.markdown_adapter import MarkdownAdapter
from document_engine.input.ocr_adapter import OcrJsonAdapter
from document_engine.input.pdf_adapter import PdfAdapter
from document_engine.input.txt_adapter import TxtAdapter
from document_engine.utils.errors import UnsupportedInputError

from .schema import RawDocument


def extract_raw_document(path: str | Path) -> RawDocument:
    source = Path(path)
    suffix = source.suffix.lower()
    adapters = {
        ".docx": DocxAdapter(),
        ".txt": TxtAdapter(),
        ".md": MarkdownAdapter(),
        ".markdown": MarkdownAdapter(),
        ".json": OcrJsonAdapter(),
        ".pdf": PdfAdapter(),
    }
    adapter = adapters.get(suffix)
    if adapter is None:
        raise UnsupportedInputError(f"Unsupported input format: {suffix}")
    return adapter.extract(source)

