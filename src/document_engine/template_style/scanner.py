from __future__ import annotations

import zipfile
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from docx import Document
from docx.oxml.ns import qn

from .errors import TemplateReadError
from .models import ParagraphScan, ScanSummary, StyleScan, TableCellParagraphScan, TableScan
from .repository import compute_sha256


class DocxLightScanner:
    def __init__(
        self,
        *,
        full_scan_paragraph_limit: int = 400,
        max_sampled_paragraphs: int = 240,
        max_sampled_tables: int = 40,
    ) -> None:
        self.full_scan_paragraph_limit = max(1, int(full_scan_paragraph_limit))
        self.max_sampled_paragraphs = max(1, int(max_sampled_paragraphs))
        self.max_sampled_tables = max(1, int(max_sampled_tables))

    @property
    def sampling_contract(self) -> str:
        return (
            f"stratified-v1:pfull={self.full_scan_paragraph_limit}:"
            f"pmax={self.max_sampled_paragraphs}:tmax={self.max_sampled_tables}"
        )

    def scan(self, template_path: str | Path) -> ScanSummary:
        path = Path(template_path)
        if not path.exists():
            raise TemplateReadError(f"Template file does not exist: {path}", {"code": "TEMPLATE_NOT_FOUND"})
        if path.suffix.lower() != ".docx":
            raise TemplateReadError(f"Template is not a .docx file: {path}")
        self._validate_docx_parts(path)

        sha = compute_sha256(path)
        document = Document(str(path))
        paragraph_style_counts: Counter[tuple[str, str]] = Counter()
        figure_style_counts: Counter[tuple[str, str]] = Counter()
        style_examples: dict[tuple[str, str], list[int]] = defaultdict(list)
        non_empty_count = 0
        for index, paragraph in enumerate(document.paragraphs):
            style_key = _style_key(paragraph)
            has_figure = bool(paragraph._p.xpath(".//w:drawing | .//w:pict"))
            if paragraph.text.strip() or has_figure:
                non_empty_count += 1
                paragraph_style_counts[style_key] += 1
                if len(style_examples[style_key]) < 3:
                    style_examples[style_key].append(index)
            if has_figure:
                figure_style_counts[style_key] += 1
        paragraph_indices = _sample_indices(
            len(document.paragraphs),
            full_limit=self.full_scan_paragraph_limit,
            budget=self.max_sampled_paragraphs,
            style_counts=paragraph_style_counts,
            style_examples=style_examples,
        )
        paragraphs = [
            _scan_paragraph(index, paragraph)
            for index in paragraph_indices
            for paragraph in [document.paragraphs[index]]
        ]
        table_style_counts: Counter[tuple[str, str]] = Counter(_style_key(table) for table in document.tables)
        table_indices = _sample_indices(
            len(document.tables),
            full_limit=self.max_sampled_tables,
            budget=self.max_sampled_tables,
        )
        tables = [_scan_table(index, document.tables[index]) for index in table_indices]
        styles = []
        for style in document.styles:
            style_id = getattr(style, "style_id", None)
            name = getattr(style, "name", None)
            if style_id and name:
                styles.append(
                    StyleScan(
                        style_id=style_id,
                        name=name,
                        type=str(getattr(style, "type", "")),
                        outline_level=_style_outline_level(style),
                        is_default=str(style.element.get(qn("w:default")) or "") in {"1", "true"},
                    )
                )
        return ScanSummary(
            source_filename=path.name,
            source_sha256=sha,
            paragraph_count=len(document.paragraphs),
            table_count=len(document.tables),
            style_count=len(styles),
            has_numbering=_has_part(path, "word/numbering.xml"),
            paragraphs=paragraphs,
            tables=tables,
            styles=styles,
            non_empty_paragraph_count=non_empty_count,
            sampled_paragraph_count=len(paragraphs),
            sampled_table_count=len(tables),
            sampling={
                "strategy": "full" if len(paragraph_indices) == len(document.paragraphs) else "deterministic_stratified",
                "paragraph_indices": paragraph_indices,
                "table_indices": table_indices,
                "contract": self.sampling_contract,
            },
            paragraph_style_usage=_usage_rows(paragraph_style_counts),
            figure_style_usage=_usage_rows(figure_style_counts),
            table_style_usage=_usage_rows(table_style_counts),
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


def _scan_paragraph(index: int, paragraph) -> ParagraphScan:
    text = paragraph.text or ""
    runs = list(paragraph.runs)
    weights = [max(len(run.text or ""), 1) for run in runs]
    total_weight = sum(weights) or 1
    style = paragraph.style
    style_size = _inherited_style_value(style, "font", "size")
    style_bold = _inherited_style_value(style, "font", "bold")
    style_italic = _inherited_style_value(style, "font", "italic")
    sizes: Counter[int] = Counter()
    bold_weight = 0
    italic_weight = 0
    for run, weight in zip(runs, weights):
        size = run.font.size if run.font.size is not None else style_size
        if size is not None:
            sizes[int(size)] += weight
        bold = run.bold if run.bold is not None else style_bold
        italic = run.italic if run.italic is not None else style_italic
        if bold is True:
            bold_weight += weight
        if italic is True:
            italic_weight += weight
    fmt = paragraph.paragraph_format
    return ParagraphScan(
        paragraph_index=index,
        text=text,
        text_sample=_sample(text),
        style_id=getattr(style, "style_id", None) if style else None,
        style_name=getattr(style, "name", None) if style else None,
        text_length=len(text.strip()),
        in_table=False,
        has_drawing=bool(paragraph._p.xpath(".//w:drawing")),
        has_image=bool(paragraph._p.xpath(".//w:drawing | .//w:pict")),
        run_count=len(runs),
        dominant_font_size_emu=sizes.most_common(1)[0][0] if sizes else None,
        bold_ratio=round(bold_weight / total_weight, 4),
        italic_ratio=round(italic_weight / total_weight, 4),
        alignment=_enum_value(_paragraph_value(paragraph, "alignment")),
        left_indent=_length(_paragraph_value(paragraph, "left_indent")),
        first_line_indent=_length(_paragraph_value(paragraph, "first_line_indent")),
        space_before=_length(_paragraph_value(paragraph, "space_before")),
        space_after=_length(_paragraph_value(paragraph, "space_after")),
        line_spacing=_length(_paragraph_value(paragraph, "line_spacing")),
        keep_with_next=_paragraph_value(paragraph, "keep_with_next"),
        keep_together=_paragraph_value(paragraph, "keep_together"),
        page_break_before=_paragraph_value(paragraph, "page_break_before"),
        outline_level=_paragraph_outline_level(paragraph),
        numbering_level=_paragraph_numbering_level(paragraph),
    )


def _paragraph_value(paragraph, attribute: str):
    direct = getattr(paragraph.paragraph_format, attribute, None)
    if direct is not None:
        return direct
    return _inherited_style_value(paragraph.style, "paragraph_format", attribute)


def _inherited_style_value(style, owner: str, attribute: str):
    current = style
    seen: set[str] = set()
    while current is not None:
        style_id = str(getattr(current, "style_id", "") or id(current))
        if style_id in seen:
            break
        seen.add(style_id)
        source = getattr(current, owner, None)
        value = getattr(source, attribute, None) if source is not None else None
        if value is not None:
            return value
        current = getattr(current, "base_style", None)
    return None


def _paragraph_outline_level(paragraph) -> int | None:
    direct = _xml_level(getattr(paragraph._p, "pPr", None), "outlineLvl")
    if direct is not None:
        return direct
    return _style_outline_level(paragraph.style)


def _style_outline_level(style) -> int | None:
    current = style
    seen: set[str] = set()
    while current is not None:
        style_id = str(getattr(current, "style_id", "") or id(current))
        if style_id in seen:
            break
        seen.add(style_id)
        level = _xml_level(getattr(current.element, "pPr", None), "outlineLvl")
        if level is not None:
            return level if 0 <= level <= 8 else None
        current = getattr(current, "base_style", None)
    return None


def _paragraph_numbering_level(paragraph) -> int | None:
    direct = _xml_level(getattr(paragraph._p, "pPr", None), "ilvl", container="numPr")
    if direct is not None:
        return direct
    current = paragraph.style
    seen: set[str] = set()
    while current is not None:
        style_id = str(getattr(current, "style_id", "") or id(current))
        if style_id in seen:
            break
        seen.add(style_id)
        level = _xml_level(getattr(current.element, "pPr", None), "ilvl", container="numPr")
        if level is not None:
            return level
        current = getattr(current, "base_style", None)
    return None


def _xml_level(p_pr, name: str, *, container: str | None = None) -> int | None:
    if p_pr is None:
        return None
    parent = p_pr.find(qn(f"w:{container}")) if container else p_pr
    element = parent.find(qn(f"w:{name}")) if parent is not None else None
    if element is None:
        return None
    try:
        return int(element.get(qn("w:val")))
    except (TypeError, ValueError):
        return None


def _length(value: Any) -> int | float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float):
        return value
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _enum_value(value: Any) -> int | str | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return str(value)


def _has_part(path: Path, part_name: str) -> bool:
    with zipfile.ZipFile(path) as archive:
        return part_name in archive.namelist()


def _sample(text: str, limit: int = 120) -> str:
    cleaned = " ".join(str(text or "").split())
    return cleaned[:limit]


def _style_key(item: Any) -> tuple[str, str]:
    style = getattr(item, "style", None)
    return (
        str(getattr(style, "style_id", "") or ""),
        str(getattr(style, "name", "") or ""),
    )


def _usage_rows(counts: Counter[tuple[str, str]]) -> list[dict[str, Any]]:
    rows = [
        {"style_id": style_id, "style_name": style_name, "count": count}
        for (style_id, style_name), count in counts.items()
        if style_id or style_name
    ]
    return sorted(rows, key=lambda item: (-int(item["count"]), str(item["style_id"]), str(item["style_name"])))


def _sample_indices(
    total: int,
    *,
    full_limit: int,
    budget: int,
    style_counts: Counter[tuple[str, str]] | None = None,
    style_examples: dict[tuple[str, str], list[int]] | None = None,
) -> list[int]:
    if total <= full_limit or total <= budget:
        return list(range(total))
    selected: list[int] = []
    seen: set[int] = set()

    def add(index: int) -> None:
        if 0 <= index < total and index not in seen and len(selected) < budget:
            selected.append(index)
            seen.add(index)

    edge = min(24, max(4, budget // 8))
    for index in range(edge):
        add(index)
    for index in range(total - edge, total):
        add(index)
    if style_counts and style_examples:
        for style_key, _ in style_counts.most_common(max(1, budget // 12)):
            for index in style_examples.get(style_key, []):
                add(index)
    remaining = budget - len(selected)
    if remaining > 0:
        window_count = max(1, math.ceil(remaining / 3))
        for slot in range(window_count):
            center = round((slot + 1) * (total - 1) / (window_count + 1))
            add(center)
            if len(selected) < budget:
                add(center - 1)
            if len(selected) < budget:
                add(center + 1)
    if len(selected) < budget:
        for index in range(total):
            add(index)
            if len(selected) == budget:
                break
    return sorted(selected)
