# mode_detector.py
from .models import DocumentSnapshot

class DocumentModeDetector:
    @staticmethod
    def detect(snapshot: DocumentSnapshot) -> str:
        paragraphs = snapshot.paragraphs
        if not paragraphs:
            return "plain"

        total_structural_paras = 0
        styled_structural_paras = 0
        manual_styled_paras = 0

        for p in paragraphs:
            # 过滤掉空行和表格内的文本
            if not p.text or p.in_table:
                continue
            
            # 判断是否具有结构性（比如：大纲级别不是正文，或者是列表项）
            is_structural = p.outline_level < 10 or bool(p.list_string)
            # 判断是否是靠视觉手动设置的“伪标题” (字号大加粗，但样式仍是正文)
            is_visual_header = (p.style_name == "正文" or p.style_name == "Normal") and p.font_size >= 14 and p.bold
            
            if is_structural:
                total_structural_paras += 1
                if p.style_name.startswith("标题") or p.style_name.startswith("Heading"):
                    styled_structural_paras += 1
            elif is_visual_header:
                total_structural_paras += 1
                manual_styled_paras += 1

        if total_structural_paras == 0:
            return "plain" # 没有明显标题，都是字
            
        styled_ratio = styled_structural_paras / total_structural_paras
        
        if styled_ratio > 0.8:
            return "styled"  # 80%以上的结构使用了真正的 Word 样式
        elif styled_ratio < 0.2 and manual_styled_paras > 0:
            return "plain"   # 几乎没用样式，全是靠加粗放大的手工格式
        else:
            return "mixed"   # 既有手工调的，也有原生样式