import os
import json
from pathlib import Path
from typing import Optional
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn, nsdecls
from docx.shared import Cm, Pt, Emu


def load_json(file_path: str) -> dict:
    with open(file_path, 'r', encoding='utf-8') as f:
        return json.load(f)


class DocumentPostProcessor:
    """
    文档后处理器：在 StyleApplier 完成段落样式后，
    用 python-docx 直接操作表格和图片的格式。
    后处理模式：先处理段落（win32com），再处理表格/图片（python-docx）。
    """

    def __init__(self, docx_path: str):
        self.docx_path = os.path.abspath(docx_path)
        self.doc: Optional[Document] = None

    def __enter__(self):
        self.doc = Document(self.docx_path)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.doc:
            self.doc.save(self.docx_path)
            self.doc = None

    # ── Table Formatting ──────────────────────────────────────────────

    def format_tables(self, preset_path: str):
        preset = load_json(preset_path).get("table", {})
        for table in self.doc.tables:
            self._apply_table_format(table, preset)

    def _apply_table_format(self, table, preset: dict):
        # 表格对齐
        align_map = {"center": 1, "left": 0, "right": 2}
        align_val = align_map.get(preset.get("alignment", "center"))
        if align_val is not None:
            tbl_pr = table._tbl.tblPr
            if tbl_pr is None:
                tbl_pr = OxmlElement('w:tblPr')
                table._tbl.insert(0, tbl_pr)
            jc = tbl_pr.find(qn('w:jc'))
            if jc is None:
                jc = OxmlElement('w:jc')
                tbl_pr.append(jc)
            jc.set(qn('w:val'), str(align_val))

        # 表格宽度：按页面百分比自适应
        width_cfg = preset.get("preferred_width", {})
        unit = width_cfg.get("unit", "pct")
        if unit == "pct":
            pct_w = str(int(width_cfg.get("width", 100) * 50))  # 100% → 5000
            tbl_pr = table._tbl.tblPr
            if tbl_pr is None:
                tbl_pr = OxmlElement('w:tblPr')
                table._tbl.insert(0, tbl_pr)
            tbl_w = tbl_pr.find(qn('w:tblW'))
            if tbl_w is None:
                tbl_w = OxmlElement('w:tblW')
                tbl_pr.append(tbl_w)
            tbl_w.set(qn('w:type'), 'pct')
            tbl_w.set(qn('w:w'), pct_w)
        elif width_cfg.get("width"):
            tbl_pr = table._tbl.tblPr
            if tbl_pr is None:
                tbl_pr = OxmlElement('w:tblPr')
                table._tbl.insert(0, tbl_pr)
            tbl_w = tbl_pr.find(qn('w:tblW'))
            if tbl_w is None:
                tbl_w = OxmlElement('w:tblW')
                tbl_pr.append(tbl_w)
            tbl_w.set(qn('w:type'), 'dxa')
            tbl_w.set(qn('w:w'), str(int(width_cfg["width"] * 567)))  # cm → twip

        # autofit
        autofit = preset.get("autofit", False)
        tbl_pr = table._tbl.tblPr
        if tbl_pr is None:
            tbl_pr = OxmlElement('w:tblPr')
            table._tbl.insert(0, tbl_pr)
        if autofit:
            autofit_elem = OxmlElement('w:tblLayout')
            autofit_elem.set(qn('w:type'), 'autofit')
            tbl_pr.append(autofit_elem)

        # 列宽自适应：遍历所有列设宽度 auto
        try:
            for col in table.columns:
                for cell in col.cells:
                    tc_pr = cell._tc.get_or_add_tcPr()
                    tc_w = tc_pr.find(qn('w:tcW'))
                    if tc_w is None:
                        tc_w = OxmlElement('w:tcW')
                        tc_pr.append(tc_w)
                    tc_w.set(qn('w:type'), 'auto')
                    tc_w.set(qn('w:w'), '0')
        except Exception:
            pass

        # 获取行列数
        rows = table.rows
        if not rows:
            return

        has_header = preset.get("header_row", {}).get("enabled", True)
        header_idx = 0 if has_header else -1

        # 遍历所有行设置格式
        for row_idx, row in enumerate(rows):
            is_header = has_header and row_idx == header_idx
            cfg = preset.get("header_row" if is_header else "body_rows", {})

            # 行高自动
            try:
                tr_pr = row._tr.get_or_add_trPr()
                tr_h = tr_pr.find(qn('w:trHeight'))
                if tr_h is None:
                    tr_h = OxmlElement('w:trHeight')
                    tr_pr.append(tr_h)
                tr_h.set(qn('w:hRule'), 'auto')
                tr_h.set(qn('w:val'), '0')
            except Exception:
                pass

            for cell in row.cells:
                # 清除默认边距，设置自定义边距
                margins = preset.get("cell_margins", {})
                self._set_cell_margins(cell, margins)

                # 段落格式
                for para in cell.paragraphs:
                    align_str = cfg.get("alignment", "center")
                    align_map_p = {"center": WD_ALIGN_PARAGRAPH.CENTER,
                                   "left": WD_ALIGN_PARAGRAPH.LEFT,
                                   "right": WD_ALIGN_PARAGRAPH.RIGHT}
                    para.alignment = align_map_p.get(align_str, WD_ALIGN_PARAGRAPH.CENTER)

                    font_size = cfg.get("font_size", 10)
                    bold = cfg.get("bold", False)
                    western = cfg.get("font_name", "Times New Roman")
                    eastern = cfg.get("east_asian_font", "宋体")

                    for run in para.runs:
                        run.font.size = Pt(font_size)
                        run.font.bold = bold
                        rPr = run._element.get_or_add_rPr()
                        rFonts = rPr.find(qn('w:rFonts'))
                        if rFonts is None:
                            rFonts = OxmlElement('w:rFonts')
                            rPr.insert(0, rFonts)
                        rFonts.set(qn('w:ascii'), western)
                        rFonts.set(qn('w:hAnsi'), western)
                        rFonts.set(qn('w:eastAsia'), eastern)

                # 底纹
                shading_color = cfg.get("shading_color")
                if shading_color:
                    self._set_cell_shading(cell, shading_color)

        # 交替行底纹
        alt_shading = preset.get("alternating_shading", {})
        if alt_shading.get("enabled", False) and has_header:
            alt_color = alt_shading.get("color", "F2F2F2")
            for row_idx in range(2, len(rows), 2):  # 从第3行开始（索引2），每隔一行
                for cell in rows[row_idx].cells:
                    self._set_cell_shading(cell, alt_color)

        # 边框
        borders_cfg = preset.get("borders", {})
        if borders_cfg.get("enabled", True):
            for row_idx, row in enumerate(rows):
                for cell in row.cells:
                    self._set_cell_borders(cell, borders_cfg, is_header=(has_header and row_idx == header_idx))

    def _set_cell_margins(self, cell, margins: dict):
        tc_pr = cell._tc.get_or_add_tcPr()
        for side, tag in [("top", "w:top"), ("bottom", "w:bottom"),
                          ("left", "w:start"), ("right", "w:end")]:
            val = margins.get(side, 0)
            if val:
                mar = OxmlElement(tag)
                mar.set(qn('w:w'), str(val))
                mar.set(qn('w:type'), 'dxa')
                tc_pr.append(mar)

    def _set_cell_shading(self, cell, color: str):
        tc_pr = cell._tc.get_or_add_tcPr()
        shd = tc_pr.find(qn('w:shd'))
        if shd is None:
            shd = OxmlElement('w:shd')
            tc_pr.append(shd)
        shd.set(qn('w:fill'), color)
        shd.set(qn('w:val'), 'clear')

    def _set_cell_borders(self, cell, borders_cfg: dict, is_header: bool = False):
        tc_pr = cell._tc.get_or_add_tcPr()
        tc_borders = OxmlElement('w:tcBorders')

        default = borders_cfg.get("default", {"style": "single", "size": 4, "color": "000000"})
        sz = str(default.get("size", 4))
        color = default.get("color", "000000")
        style = "single"

        # 所有边
        for edge in ('top', 'start', 'bottom', 'end', 'insideH', 'insideV'):
            elem = OxmlElement(f'w:{edge}')
            elem.set(qn('w:val'), style)
            elem.set(qn('w:sz'), sz)
            elem.set(qn('w:space'), '0')
            elem.set(qn('w:color'), color)
            tc_borders.append(elem)

        # 表头底部加粗
        if is_header:
            hb_sz = str(borders_cfg.get("header_bottom", {}).get("size", 8))
            hb_color = borders_cfg.get("header_bottom", {}).get("color", color)
            bottom = tc_borders.find(qn('w:bottom'))
            if bottom is not None:
                bottom.set(qn('w:sz'), hb_sz)
                bottom.set(qn('w:color'), hb_color)

        tc_pr.append(tc_borders)

    # ── Image Formatting ──────────────────────────────────────────────

    def format_images(self, preset_path: str):
        preset = load_json(preset_path).get("image", {})
        for para in self.doc.paragraphs:
            if self._is_standalone_image(para):
                self._apply_image_format(para, preset)

    def _is_standalone_image(self, para) -> bool:
        if para.text.strip():
            return False
        for run in para.runs:
            drawings = run._element.findall(qn('w:drawing'))
            if drawings:
                return True
            blips = run._element.findall('.//' + qn('a:blip'))
            if blips:
                return True
        return False

    def _apply_image_format(self, para, preset: dict):
        # 段落对齐
        align_str = preset.get("alignment", "center")
        align_map = {"center": WD_ALIGN_PARAGRAPH.CENTER,
                     "left": WD_ALIGN_PARAGRAPH.LEFT,
                     "right": WD_ALIGN_PARAGRAPH.RIGHT}
        para.alignment = align_map.get(align_str, WD_ALIGN_PARAGRAPH.CENTER)

        # 约束图片最大宽度
        max_width = preset.get("max_width_cm")
        constrain = preset.get("constrain_proportion", True)
        if max_width and constrain:
            max_emu = int(max_width * 360000)  # cm → EMU
            for run in para.runs:
                for drawing in run._element.findall(qn('w:drawing')):
                    extents = drawing.findall('.//' + qn('wp:extent'))
                    for ext in extents:
                        cx_str = ext.get('cx')
                        cy_str = ext.get('cy')
                        if cx_str and cy_str:
                            cx = int(cx_str)
                            cy = int(cy_str)
                            if cx > max_emu:
                                ratio = max_emu / cx
                                ext.set('cx', str(int(max_emu)))
                                ext.set('cy', str(int(cy * ratio)))
