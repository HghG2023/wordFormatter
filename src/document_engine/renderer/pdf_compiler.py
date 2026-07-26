from __future__ import annotations

from pathlib import Path
from typing import Dict


def compile_pdf(input_docx: str | Path, output_pdf: str | Path) -> Dict[str, str]:
    return {
        "status": "unsupported",
        "input_docx": str(input_docx),
        "output_pdf": str(output_pdf),
        "message": "PDF compilation interface is reserved for Word COM or LibreOffice backend.",
    }

