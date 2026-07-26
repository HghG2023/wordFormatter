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

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_filename": self.source_filename,
            "source_sha256": self.source_sha256,
            "paragraph_count": self.paragraph_count,
            "table_count": self.table_count,
            "style_count": self.style_count,
            "has_numbering": self.has_numbering,
            "paragraphs": [item.to_dict() for item in self.paragraphs],
            "tables": [item.to_dict() for item in self.tables],
            "styles": [item.to_dict() for item in self.styles],
        }
