"""Generate the privacy-free DOCX input and template used by examples/tests."""

from __future__ import annotations

from pathlib import Path
import struct
import zlib

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt


ROOT = Path(__file__).resolve().parent / "enterprise"
TEMPLATE_DIR = ROOT / "template_package"


def build() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
    image_path = ROOT / "sample.png"
    image_path.write_bytes(_build_png())
    _build_input(ROOT / "input.docx", image_path)
    _build_template(TEMPLATE_DIR / "template.docx")


def _build_input(path: Path, image_path: Path) -> None:
    document = Document()
    odd = document.styles.add_style("输入不规则样式", WD_STYLE_TYPE.PARAGRAPH)
    odd._element.set(qn("w:styleId"), "InputOddStyle")
    odd.font.name = "Arial"
    odd.font.size = Pt(10)

    title = document.add_paragraph("企业文档语义编译示例", style="Title")
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for text in [
        "第一章 总体说明",
        "1.1 适用范围",
        "1.1.1 系统结构",
        "1.1.1.1 决策协议",
        "1.1.1.1.1 渲染约束",
        "1.1.1.1.1.1 审计追踪",
    ]:
        paragraph = document.add_paragraph(text, style="输入不规则样式")
        paragraph.paragraph_format.keep_with_next = True
    document.add_paragraph("本段是普通正文，用于验证正文不会被大规模误判为标题，并验证原始可见文本在处理前后保持完全一致。", style="输入不规则样式")
    document.add_paragraph("简短说明", style="输入不规则样式")
    document.add_picture(str(image_path), width=Inches(1.0))
    document.add_paragraph("图1-1 语义流水线示意", style="输入不规则样式")
    document.add_paragraph("表1-1 验收指标", style="输入不规则样式")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "指标"
    table.cell(0, 1).text = "结果"
    table.cell(1, 0).text = "完整性"
    table.cell(1, 1).text = "通过"
    document.add_paragraph("参考文献", style="输入不规则样式")
    document.add_paragraph("[1] 示例资料。", style="输入不规则样式")
    document.save(path)


def _build_template(path: Path) -> None:
    document = Document()
    styles = document.styles
    _paragraph_style(styles, "企业文档标题", "CorpDocumentTitle", 22, True, WD_ALIGN_PARAGRAPH.CENTER)
    for level in range(1, 7):
        _paragraph_style(styles, f"企业标题{level}", f"CorpHeading{level}", max(11, 18 - level), True, None)
    _paragraph_style(styles, "企业正文", "CorpBody", 11, False, None)
    _paragraph_style(styles, "企业图片容器", "CorpFigureContainer", 11, False, WD_ALIGN_PARAGRAPH.CENTER)
    _paragraph_style(styles, "企业题注", "CorpCaption", 10, False, WD_ALIGN_PARAGRAPH.CENTER)
    table_style = styles.add_style("企业表格", WD_STYLE_TYPE.TABLE)
    table_style._element.set(qn("w:styleId"), "CorpTable")
    document.add_paragraph("企业模板样式载体", style="企业正文")
    document.save(path)


def _paragraph_style(styles, name: str, style_id: str, size: int, bold: bool, alignment) -> None:
    style = styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
    style._element.set(qn("w:styleId"), style_id)
    style.font.name = "Arial"
    style.font.size = Pt(size)
    style.font.bold = bold
    if alignment is not None:
        style.paragraph_format.alignment = alignment


def _build_png(width: int = 64, height: int = 64) -> bytes:
    """Build a small valid RGB PNG using only the Python standard library."""

    def chunk(kind: bytes, payload: bytes) -> bytes:
        checksum = zlib.crc32(kind + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", checksum)

    row = bytes((42, 111, 151)) * width
    pixels = b"".join(b"\x00" + row for _ in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(pixels, level=9))
        + chunk(b"IEND", b"")
    )


if __name__ == "__main__":
    build()
