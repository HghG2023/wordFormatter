from __future__ import annotations

import argparse
import json
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn


def inspect_docx(path: Path) -> dict[str, object]:
    document = Document(str(path))
    tables: list[dict[str, object]] = []
    for table_index, table in enumerate(document.tables):
        rows: list[dict[str, object]] = []
        for row_index, row in enumerate(table.rows):
            cells: list[dict[str, object]] = []
            for column_index, cell in enumerate(row.cells):
                paragraphs: list[dict[str, object]] = []
                for paragraph_index, paragraph in enumerate(cell.paragraphs):
                    runs: list[dict[str, object]] = []
                    for run in paragraph.runs:
                        rpr = run._r.get_or_add_rPr()
                        fonts = rpr.get_or_add_rFonts()
                        runs.append(
                            {
                                "text": run.text,
                                "bold": run.bold,
                                "size_pt": run.font.size.pt if run.font.size else None,
                                "font": run.font.name,
                                "ascii": fonts.get(qn("w:ascii")),
                                "hAnsi": fonts.get(qn("w:hAnsi")),
                                "eastAsia": fonts.get(qn("w:eastAsia")),
                            }
                        )
                    paragraphs.append(
                        {
                            "index": paragraph_index,
                            "text": paragraph.text,
                            "alignment": str(paragraph.alignment),
                            "left_indent": _length(paragraph.paragraph_format.left_indent),
                            "right_indent": _length(paragraph.paragraph_format.right_indent),
                            "first_line_indent": _length(paragraph.paragraph_format.first_line_indent),
                            "space_before": _length(paragraph.paragraph_format.space_before),
                            "space_after": _length(paragraph.paragraph_format.space_after),
                            "line_spacing": str(paragraph.paragraph_format.line_spacing),
                            "runs": runs,
                        }
                    )
                cells.append(
                    {
                        "index": column_index,
                        "text": cell.text,
                        "vertical_alignment": str(cell.vertical_alignment),
                        "width": _length(cell.width),
                        "paragraphs": paragraphs,
                    }
                )
            rows.append({"index": row_index, "height": _length(row.height), "cells": cells})
        tables.append(
            {
                "index": table_index,
                "style": table.style.name if table.style else None,
                "row_count": len(table.rows),
                "column_count": len(table.columns),
                "autofit": table.autofit,
                "rows": rows,
            }
        )
    return {
        "path": str(path.resolve()),
        "paragraph_count": len(document.paragraphs),
        "table_count": len(document.tables),
        "section_count": len(document.sections),
        "tables": tables,
    }


def _length(value: object) -> float | None:
    return round(float(value.pt), 3) if value is not None and hasattr(value, "pt") else None


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect DOCX table formatting as JSON.")
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    payload = json.dumps(inspect_docx(args.input), ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    else:
        print(payload)


if __name__ == "__main__":
    main()
