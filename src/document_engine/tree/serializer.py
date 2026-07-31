from __future__ import annotations

from pathlib import Path

from document_engine.utils.json_io import from_json_file, to_json_file

from .schema import DocumentTree


def save_document_tree(tree: DocumentTree, path: str | Path) -> Path:
    return to_json_file(tree.to_dict(), path)


def load_document_tree(path: str | Path) -> DocumentTree:
    return from_json_file(path, DocumentTree)

