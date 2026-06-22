from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from docx import Document

from document_engine.raw.schema import RawDocument, RawItem


class DocxAdapter:
    """DOCX adapter using python-docx as a portable OOXML fallback."""

    def extract(self, path: str | Path) -> RawDocument:
        source = Path(path)
        document = Document(str(source))
        raw = RawDocument(source_path=str(source), source_format="docx")

        for index, paragraph in enumerate(document.paragraphs):
            text = paragraph.text or ""
            metadata = {
                "runs": len(paragraph.runs),
                "has_image": any("<w:drawing" in run._element.xml or "<a:blip" in run._element.xml for run in paragraph.runs),
                "has_math": "m:oMath" in paragraph._element.xml or "m:oMathPara" in paragraph._element.xml,
            }
            raw.items.append(
                RawItem(
                    source_ref=f"paragraph:{index}",
                    raw_type="paragraph",
                    text=text,
                    style=_paragraph_style(paragraph),
                    position={"index": index},
                    metadata=metadata,
                )
            )

        for index, table in enumerate(document.tables):
            raw.items.append(
                RawItem(
                    source_ref=f"table:{index}",
                    raw_type="table",
                    content=_table_content(table),
                    position={"index": index},
                    metadata={
                        "rows": len(table.rows),
                        "columns": len(table.columns) if table.rows else 0,
                    },
                )
            )

        image_index = 0
        for rel_id, rel in document.part.rels.items():
            if "image" not in rel.reltype:
                continue
            raw.items.append(
                RawItem(
                    source_ref=f"image:{image_index}",
                    raw_type="image",
                    content={"relationship_id": rel_id, "target_ref": str(rel.target_ref)},
                    position={"index": image_index},
                    metadata={"content_type": getattr(rel.target_part, "content_type", "")},
                )
            )
            image_index += 1

        raw.metadata.update(
            {
                "paragraphs": len(document.paragraphs),
                "tables": len(document.tables),
                "images": image_index,
                "extractor": "python-docx",
            }
        )
        return raw


def _paragraph_style(paragraph: Any) -> Dict[str, Any]:
    style = paragraph.style
    fmt = paragraph.paragraph_format
    return {
        "name": style.name if style else "",
        "style_id": style.style_id if style else "",
        "alignment": fmt.alignment,
        "left_indent": _emu(fmt.left_indent),
        "first_line_indent": _emu(fmt.first_line_indent),
        "space_before": _emu(fmt.space_before),
        "space_after": _emu(fmt.space_after),
    }


def _emu(value: Any) -> int | None:
    return int(value) if value is not None else None


def _table_content(table: Any) -> list[list[str]]:
    return [[cell.text for cell in row.cells] for row in table.rows]
