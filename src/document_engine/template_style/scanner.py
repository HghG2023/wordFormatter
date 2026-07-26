from __future__ import annotations

import zipfile
from pathlib import Path

from docx import Document

from .errors import TemplateReadError
from .models import ParagraphScan, ScanSummary, StyleScan, TableCellParagraphScan, TableScan
from .repository import compute_sha256


class DocxLightScanner:
    def scan(self, template_path: str | Path) -> ScanSummary:
        path = Path(template_path)
        if not path.exists():
            raise TemplateReadError(f"Template file does not exist: {path}", {"code": "TEMPLATE_NOT_FOUND"})
        if path.suffix.lower() != ".docx":
            raise TemplateReadError(f"Template is not a .docx file: {path}")
        self._validate_docx_parts(path)

        sha = compute_sha256(path)
        document = Document(str(path))
        paragraphs = [
            ParagraphScan(
                paragraph_index=index,
                text=paragraph.text,
                text_sample=_sample(paragraph.text),
                style_id=getattr(paragraph.style, "style_id", None) if paragraph.style else None,
                style_name=getattr(paragraph.style, "name", None) if paragraph.style else None,
                text_length=len(paragraph.text.strip()),
                in_table=False,
                has_drawing=bool(paragraph._p.xpath(".//w:drawing")),
                has_image=bool(paragraph._p.xpath(".//w:drawing | .//w:pict")),
            )
            for index, paragraph in enumerate(document.paragraphs)
        ]
        tables = [_scan_table(index, table) for index, table in enumerate(document.tables)]
        styles = []
        for style in document.styles:
            style_id = getattr(style, "style_id", None)
            name = getattr(style, "name", None)
            if style_id and name:
                styles.append(StyleScan(style_id=style_id, name=name, type=str(getattr(style, "type", ""))))
        return ScanSummary(
            source_filename=path.name,
            source_sha256=sha,
            paragraph_count=len(paragraphs),
            table_count=len(tables),
            style_count=len(styles),
            has_numbering=_has_part(path, "word/numbering.xml"),
            paragraphs=paragraphs,
            tables=tables,
            styles=styles,
        )

    def _validate_docx_parts(self, path: Path) -> None:
        try:
            with zipfile.ZipFile(path) as archive:
                names = set(archive.namelist())
        except zipfile.BadZipFile as exc:
            raise TemplateReadError(f"Template cannot be opened as docx: {path}") from exc
        if "word/document.xml" not in names:
            raise TemplateReadError("Template missing word/document.xml", {"code": "TEMPLATE_MISSING_DOCUMENT_XML"})
        if "word/styles.xml" not in names:
            raise TemplateReadError("Template missing word/styles.xml", {"code": "TEMPLATE_MISSING_STYLES_XML"})


def _scan_table(index: int, table) -> TableScan:
    cells = []
    cell_paragraphs = []
    for row_index, row in enumerate(table.rows):
        row_values = []
        for cell_index, cell in enumerate(row.cells):
            row_values.append(_sample(cell.text, limit=80))
            for paragraph_index, paragraph in enumerate(cell.paragraphs):
                cell_paragraphs.append(
                    TableCellParagraphScan(
                        table_index=index,
                        row_index=row_index,
                        cell_index=cell_index,
                        paragraph_index=paragraph_index,
                        text=paragraph.text,
                        text_sample=_sample(paragraph.text),
                        style_id=getattr(paragraph.style, "style_id", None) if paragraph.style else None,
                        style_name=getattr(paragraph.style, "name", None) if paragraph.style else None,
                    )
                )
        cells.append(row_values)
    text = " ".join(" ".join(row) for row in cells)
    cols = max((len(row) for row in cells), default=0)
    return TableScan(
        table_index=index,
        rows=len(cells),
        cols=cols,
        text_sample=_sample(text),
        style_id=getattr(table.style, "style_id", None) if table.style else None,
        style_name=getattr(table.style, "name", None) if table.style else None,
        cells=cells,
        cell_paragraphs=cell_paragraphs,
    )


def _has_part(path: Path, part_name: str) -> bool:
    with zipfile.ZipFile(path) as archive:
        return part_name in archive.namelist()


def _sample(text: str, limit: int = 120) -> str:
    cleaned = " ".join(str(text or "").split())
    return cleaned[:limit]
