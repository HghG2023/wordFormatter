from __future__ import annotations

from pathlib import Path

from document_engine.utils.json_io import from_json_file, to_json_file

from .schema import RenderTree


def save_render_tree(render_tree: RenderTree, path: str | Path) -> Path:
    return to_json_file(render_tree.to_dict(), path)


def load_render_tree(path: str | Path) -> RenderTree:
    return from_json_file(path, RenderTree)

