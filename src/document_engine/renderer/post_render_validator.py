from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from document_engine.quality.content_integrity import compare_content_integrity


def validate_post_render(source_docx: str | Path, output_docx: str | Path) -> Dict[str, Any]:
    """Run the non-COM integrity gate after every in-place compilation."""

    return compare_content_integrity(source_docx, output_docx)
