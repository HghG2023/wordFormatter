# models.py
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Any

@dataclass
class ParagraphData:
    index: int
    global_para_id: int
    text: str
    style_name: str
    outline_level: int
    list_string: str
    font_name: str
    font_size: float
    bold: bool
    alignment: int
    left_indent: float
    first_line_indent: float
    space_before: float
    space_after: float
    has_image: bool
    has_math: bool
    in_table: bool

@dataclass
class TableData:
    index: int
    table_id : str
    num_rows: int
    num_cols: int
    has_header_row: bool
    borders: Dict[str, Any] = field(default_factory=dict)

@dataclass
class ImageData:
    shape_id: int
    image_id: str
    anchor_para_index: int
    width: float
    height: float
    type: str # "inline" or "floating"

@dataclass
class FormulaData:
    para_index: int
    math_zone_count: int

@dataclass
class DocumentMetadata:
    mode: str = "unknown"
    total_paragraphs: int = 0
    total_tables: int = 0
    total_images: int = 0

@dataclass
class DocumentSnapshot:
    metadata: DocumentMetadata
    paragraphs: List[ParagraphData] = field(default_factory=list)
    tables: List[TableData] = field(default_factory=list)
    images: List[ImageData] = field(default_factory=list)
    formulas: List[FormulaData] = field(default_factory=list)
    sections: List[Any] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)