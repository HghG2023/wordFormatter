# extractor.py
import os
import win32com.client
from .models import DocumentSnapshot, DocumentMetadata, ParagraphData, TableData, ImageData, FormulaData

# Word COM Constants
wdUndefined = 9999999
wdWithInTable = 12
wdOutlineLevelBodyText = 10

class DocxExtractor:
    def __init__(self, file_path: str):
        self.file_path = os.path.abspath(file_path)
        self.word_app = None
        self.doc = None

    def __enter__(self):
        # 启动 Word 应用程序 (隐藏界面以加速)
        self.word_app = win32com.client.DispatchEx("Word.Application")
        self.word_app.Visible = False
        self.word_app.DisplayAlerts = False
        # 以只读模式打开
        self.doc = self.word_app.Documents.Open(self.file_path, ReadOnly=True)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.doc:
            self.doc.Close(SaveChanges=False)
        if self.word_app:
            self.word_app.Quit()

    def _safe_float(self, value) -> float:
        """处理 Word 中的混合格式引发的 wdUndefined 值"""
        if value == wdUndefined or value is None:
            return 0.0
        return float(value)

    def _safe_bool(self, value) -> bool:
        if value == wdUndefined or value is None:
            return False
        return bool(value)

    def extract_snapshot(self) -> DocumentSnapshot:
        snapshot = DocumentSnapshot(metadata=DocumentMetadata())
        
        # 首先提取表格和图片位置信息（为了跟踪段落关系）
        self._extract_tables(snapshot)
        self._extract_images(snapshot)
        
        # 提取段落、公式和图片分布（跳过表格中的段落）
        self._extract_paragraphs(snapshot)
        
        # 汇总基础元数据
        snapshot.metadata.total_paragraphs = len(snapshot.paragraphs)
        snapshot.metadata.total_tables = len(snapshot.tables)
        snapshot.metadata.total_images = len(snapshot.images)
        
        return snapshot

    def _extract_paragraphs(self, snapshot: DocumentSnapshot):
        """提取段落，跳过表格内的段落，记录 global_para_id 映射回 Word 原生索引"""
        for i, para in enumerate(self.doc.Paragraphs):
            # i 是 Word 原生段落索引（0-based），global_para_id = i + 1（1-based）
            global_para_id = i + 1

            # 检查段落是否在表格内
            if para.Range.Information(wdWithInTable):
                continue  # 跳过表格中的段落
            
            range_obj = para.Range
            
            # 清理 Word 特有的段落标记 \r (回车) 和 \x07 (表格单元格结束)
            text = range_obj.Text.replace('\r', '').replace('\x07', '').strip()
            
            # 获取字体属性 (如果段落中有多种字体，可能会返回 wdUndefined，退化取第一个字符的属性)
            font_name = range_obj.Font.Name
            if font_name == wdUndefined:
                 font_name = range_obj.Characters(1).Font.Name if range_obj.Characters.Count > 0 else "Unknown"
                 
            font_size = self._safe_float(range_obj.Font.Size)
            if font_size == 0.0 and range_obj.Characters.Count > 0:
                 font_size = self._safe_float(range_obj.Characters(1).Font.Size)

            # 解析内联对象状态
            has_image = range_obj.InlineShapes.Count > 0
            math_count = range_obj.OMaths.Count
            has_math = math_count > 0

            para_data = ParagraphData(
                index=len(snapshot.paragraphs),  # 使用实际提取的段落索引
                global_para_id=global_para_id,   # Word 原生段落索引（1-based）
                text=text,
                style_name=para.Style.NameLocal,
                outline_level=para.OutlineLevel,
                list_string=range_obj.ListFormat.ListString,
                font_name=font_name,
                font_size=font_size,
                bold=self._safe_bool(range_obj.Font.Bold),
                alignment=para.Format.Alignment,
                left_indent=self._safe_float(para.Format.LeftIndent),
                first_line_indent=self._safe_float(para.Format.FirstLineIndent),
                space_before=self._safe_float(para.Format.SpaceBefore),
                space_after=self._safe_float(para.Format.SpaceAfter),
                has_image=has_image,
                has_math=has_math,
                in_table=False  # 已在上面跳过了表格中的段落
            )
            snapshot.paragraphs.append(para_data)

            # 记录公式
            if has_math:
                snapshot.formulas.append(FormulaData(
                    para_index=para_data.index, 
                    math_zone_count=math_count
                ))

    def _extract_tables(self, snapshot: DocumentSnapshot):
        """提取所有表格，为每个表格分配唯一 ID"""
        for table_idx, table_obj in enumerate(self.doc.Tables):
            try:
                num_rows = table_obj.Rows.Count
                num_cols = table_obj.Columns.Count
                has_header = table_obj.HeadingFormat
            except Exception as e:
                # 若表格对象获取失败（如嵌套表、索引错乱），回退为空值
                num_rows = 0
                num_cols = 0
                has_header = False

            # 生成唯一 ID：TABLE_<索引>
            table_id = f"TABLE_{table_idx}"

            snapshot.tables.append(TableData(
                table_id=table_id,
                index=table_idx,
                num_rows=num_rows,
                num_cols=num_cols,
                has_header_row=has_header
            ))

    def _extract_images(self, snapshot: DocumentSnapshot):
        """提取所有图片（内联和浮动），为每个图片分配唯一 ID"""
        
        # 提取嵌入式图片 (InlineShapes)
        for i, shape in enumerate(self.doc.InlineShapes):
            # 生成唯一 ID：IMG_INLINE_<索引>
            image_id = f"IMG_INLINE_{i}"
            
            snapshot.images.append(ImageData(
                image_id=image_id,
                shape_id=i,
                anchor_para_index=-1,  # 获取段落索引在 COM 中极其昂贵，可通过位置反推
                width=self._safe_float(shape.Width),
                height=self._safe_float(shape.Height),
                type="inline"
            ))
        
        # 提取浮动式图片 (Shapes)
        inline_count = len(self.doc.InlineShapes)
        for i, shape in enumerate(self.doc.Shapes):
            # 生成唯一 ID：IMG_FLOATING_<索引>
            image_id = f"IMG_FLOATING_{i}"
            
            snapshot.images.append(ImageData(
                image_id=image_id,
                shape_id=i + inline_count,
                anchor_para_index=-1,
                width=self._safe_float(shape.Width),
                height=self._safe_float(shape.Height),
                type="floating"
            ))