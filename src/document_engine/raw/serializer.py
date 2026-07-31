from __future__ import annotations

from pathlib import Path

from document_engine.utils.json_io import from_json_file, to_json_file

from .schema import RawDocument


def save_raw_document(raw_document: RawDocument, path: str | Path) -> Path:
    return to_json_file(raw_document, path)


def load_raw_document(path: str | Path) -> RawDocument:
    return from_json_file(path, RawDocument)

