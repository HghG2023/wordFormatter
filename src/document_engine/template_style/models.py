from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass(frozen=True)
class ParagraphScan:
    paragraph_index: int
    text: str
    text_sample: str
    style_id: str | None = None
    style_name: str | None = None
    text_length: int = 0
    in_table: bool = False
    has_drawing: bool = False
    has_image: bool = False
    run_count: int = 0
    dominant_font_size_emu: int | None = None
    bold_ratio: float = 0.0
    italic_ratio: float = 0.0
    alignment: int | str | None = None
    left_indent: int | None = None
    first_line_indent: int | None = None
    space_before: int | None = None
    space_after: int | None = None
    line_spacing: int | float | None = None
    keep_with_next: bool | None = None
    keep_together: bool | None = None
    page_break_before: bool | None = None
    outline_level: int | None = None
    numbering_level: int | None = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TableCellParagraphScan:
    table_index: int
    row_index: int
    cell_index: int
    paragraph_index: int
    text: str
    text_sample: str
    style_id: str | None = None
    style_name: str | None = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TableScan:
    table_index: int
    rows: int
    cols: int
    text_sample: str
    style_id: str | None = None
    style_name: str | None = None
    cells: List[List[str]] = field(default_factory=list)
    cell_paragraphs: List[TableCellParagraphScan] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["cell_paragraphs"] = [item.to_dict() for item in self.cell_paragraphs]
        return data


@dataclass(frozen=True)
class StyleScan:
    style_id: str
    name: str
    type: str
    outline_level: int | None = None
    is_default: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ScanSummary:
    source_filename: str
    source_sha256: str
    paragraph_count: int
    table_count: int
    style_count: int
    has_numbering: bool
    paragraphs: List[ParagraphScan] = field(default_factory=list)
    tables: List[TableScan] = field(default_factory=list)
    styles: List[StyleScan] = field(default_factory=list)
    non_empty_paragraph_count: int = 0
    sampled_paragraph_count: int = 0
    sampled_table_count: int = 0
    sampling: Dict[str, Any] = field(default_factory=dict)
    paragraph_style_usage: List[Dict[str, Any]] = field(default_factory=list)
    figure_style_usage: List[Dict[str, Any]] = field(default_factory=list)
    table_style_usage: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_filename": self.source_filename,
            "source_sha256": self.source_sha256,
            "paragraph_count": self.paragraph_count,
            "table_count": self.table_count,
            "style_count": self.style_count,
            "has_numbering": self.has_numbering,
            "non_empty_paragraph_count": self.non_empty_paragraph_count,
            "sampled_paragraph_count": self.sampled_paragraph_count,
            "sampled_table_count": self.sampled_table_count,
            "sampling": self.sampling,
            "paragraph_style_usage": self.paragraph_style_usage,
            "figure_style_usage": self.figure_style_usage,
            "table_style_usage": self.table_style_usage,
            "paragraphs": [item.to_dict() for item in self.paragraphs],
            "tables": [item.to_dict() for item in self.tables],
            "styles": [item.to_dict() for item in self.styles],
        }
