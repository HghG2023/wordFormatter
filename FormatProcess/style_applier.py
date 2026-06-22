import os
import shutil
import tempfile
from pathlib import Path
from typing import List, Dict, Optional, Any
import win32com.client
from win32com.client import constants
from .style_resolver import split_style_candidates

class StyleApplier:
    """
    Word 模板样式应用器
    1. 基于模板样式库，为输入文档创建可排版副本
    2. 提供统一接口赋予段落、表格、图片格式
    """

    def __init__(self, input_path: str, template_path: str):
        """
        :param input_path: 原始输入 Word 文档路径
        :param template_path: 模板 Word 文档路径（包含规范样式定义）
        """
        self.input_path = Path(input_path)
        self.template_path = Path(template_path)
        # 创建临时副本，后续所有修改都在副本上进行
        self._temp_dir = tempfile.mkdtemp()
        self.work_path = Path(self._temp_dir) / f"styled_{self.input_path.name}"
        shutil.copy2(self.input_path, self.work_path)
        self._word = None
        self._doc = None
        self._template_doc = None

    def _ensure_word(self):
        """延迟启动 Word 应用，避免资源浪费"""
        if self._word is None:
            self._word = win32com.client.Dispatch("Word.Application")
            self._word.Visible = False

    def _open_work_doc(self):
        """打开工作文档（仅一次）"""
        if self._doc is None:
            self._ensure_word()
            self._doc = self._word.Documents.Open(str(self.work_path))
    def copy_template_styles(self, style_names: List[str] = None):
        """
        将模板中的指定样式复制到工作文档中
        :param style_names: 要复制的样式名称列表。如果为 None，则复制所有样式
                        示例: ["标题 1", "正文", "列表段落"]
        """
        try:
            self._ensure_word()
            self._open_work_doc()

            # 如果没有指定样式，则从模板获取所有样式
            if style_names is None:
                template_doc = self._word.Documents.Open(str(self.template_path), ReadOnly=True)
                style_names = []
                
                for i in range(1, template_doc.Styles.Count + 1):
                    try:
                        sty = template_doc.Styles(i)
                        # 只复制段落样式、字符样式、列表样式（Type 1,2,5）
                        if sty.Type in (1, 2, 5):
                            style_names.append(sty.NameLocal)
                    except Exception:
                        pass

                template_doc.Close(False)
                print(f"从模板检测到 {len(style_names)} 个样式")

            # 使用 OrganizerCopy 复制指定样式
            copied_count = 0
            failed_styles = []
            
            for style_name in style_names:
                candidates = split_style_candidates(style_name)
                copied = False
                for sn in candidates:
                    try:
                        self._word.OrganizerCopy(
                            Source=str(self.template_path),
                            Destination=str(self.work_path),
                            Name=sn,
                            Object=0
                        )
                        copied = True
                        copied_count += 1
                        break
                    except Exception:
                        continue
                if not copied:
                    failed_styles.append(style_name)

            total = len(style_names)
            if failed_styles:
                details = "; ".join(f"'{s}': 候选名均无效" for s in failed_styles)
                print(f"样式复制: 成功 {copied_count}/{total}, 失败: [{details}]")
            else:
                print(f"样式复制: 成功 {copied_count}/{total}")

            # 关闭并重开文档，确保新样式在 COM 对象中完全可见
            if self._doc:
                self._doc.Close(SaveChanges=True)
                self._doc = None
            self._open_work_doc()

        except Exception as e:
            print(f"✗ win32com 复制样式失败({e})，尝试使用 python-docx 合并样式...")
            self._copy_styles_via_docx(style_names)

    def _copy_styles_via_docx(self, style_names: List[str] = None):
        """python-docx 降级方案：合并指定 styles.xml"""
        try:
            from docx import Document
            import copy

            src_doc = Document(str(self.template_path))
            dst_doc = Document(str(self.work_path))

            ns = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
            dst_styles = dst_doc.styles.element
            # 记录目标已有样式 ID
            existing = {s.get(f'{{{ns}}}styleId') for s in dst_styles.findall(f'{{{ns}}}style')}

            copied_count = 0
            
            for style in src_doc.styles.element.findall(f'{{{ns}}}style'):
                sid = style.get(f'{{{ns}}}styleId')
                
                # 如果指定了样式列表，则只复制列表中的样式
                if style_names is not None:
                    # 获取样式的显示名称
                    name_elem = style.find(f'{{{ns}}}name')
                    style_display_name = name_elem.get(f'{{{ns}}}val') if name_elem is not None else sid
                    
                    if style_display_name not in style_names and sid not in style_names:
                        continue
                
                if sid not in existing and sid != 'Normal':
                    dst_styles.append(copy.deepcopy(style))
                    existing.add(sid)
                    copied_count += 1

            dst_doc.save(str(self.work_path))
            print(f"样式复制(fallback): 成功 {copied_count} 个样式")
            
        except ImportError:
            print("✗ python-docx 未安装，请运行: pip install python-docx lxml")
        except Exception as e:
            print(f"✗ python-docx 方案也失败: {e}")
        
    def apply_paragraph_styles_V3(self, mapping: List[Dict[str, Any]], rewrite_text: bool = False):
        self._open_work_doc()
        success_count = 0
        failed_count = 0
        failed_details = []

        for item in mapping:
            idx = item.get('index')
            global_para_id = item.get('global_para_id')
            style_name = item.get('set_style')
            clean_text = item.get('clean_text')
            original_text = item.get('text', '')

            if not style_name:
                failed_count += 1
                continue

            word_idx = global_para_id if global_para_id is not None else (idx + 1 if idx is not None else None)
            if not word_idx:
                failed_details.append((f"entry@{idx}", "缺少索引信息"))
                failed_count += 1
                continue

            total_paras = self._doc.Paragraphs.Count
            if word_idx < 1 or word_idx > total_paras:
                failed_details.append((f"段落{word_idx}", f"索引超出范围(文档共{total_paras}段)"))
                failed_count += 1
                continue

            try:
                para = self._doc.Paragraphs(word_idx)
                should_rewrite = bool(item.get("rewrite_text", rewrite_text))
                if should_rewrite and clean_text and clean_text.strip():
                    clean_text_clean = ' '.join(clean_text.replace('\r', ' ').replace('\n', ' ').split())
                    original_text = para.Range.Text
                    original_clean = ' '.join(original_text.replace('\r', ' ').replace('\n', ' ').split())

                    if clean_text_clean != original_clean:
                        has_picture = para.Range.InlineShapes.Count > 0
                        if has_picture:
                            print(f"ℹ 段落 {word_idx} 包含图片，跳过文本替换（仅应用样式）")
                        else:
                            try:
                                rng = para.Range
                                total_len = rng.End - rng.Start
                                if total_len <= 1:
                                    rng.Text = clean_text_clean
                                else:
                                    text_rng = self._doc.Range(rng.Start, rng.End - 1)
                                    text_rng.Delete()
                                    text_rng.Text = clean_text_clean
                            except Exception as e:
                                print(f"⚠ 段落 {word_idx} 文本替换失败（已跳过）: {e}")

                style_candidates = split_style_candidates(style_name)
                applied = False
                for sn in style_candidates:
                    try:
                        self._doc.Styles(sn)
                        para.Style = sn
                        applied = True
                        success_count += 1
                        break
                    except Exception:
                        continue
                if not applied:
                    raise Exception(f"所有候选名均无效")

            except Exception as e:
                failed_details.append((f"段落{word_idx}", str(e).split('\n')[0][:60]))
                failed_count += 1

        total = len(mapping)
        if failed_details:
            details = "; ".join(f"{ident}: {reason}" for ident, reason in failed_details[:5])
            if len(failed_details) > 5:
                details += f" ... 等{len(failed_details)}处"
            print(f"段落样式应用: 成功 {success_count}/{total}, 失败: [{details}]")
        else:
            print(f"段落样式应用: 成功 {success_count}/{total}")
    
  
    def apply_table_formats(self, mapping: List[Dict[str, Any]]):
        """
        预留接口：调整表格格式
        :param mapping: [{"table_index": 0, "borders": {...}, "alignment": "center", ...}]
        """
        print("表格格式调整接口已预留，待实现具体需求。")

    def apply_image_formats(self, mapping: List[Dict[str, Any]]):
        """
        预留接口：调整图片尺寸/环绕
        :param mapping: [{"shape_id": 0, "width_cm": 16, ...}]
        """
        print("图片格式调整接口已预留，待实现具体需求。")

    def save_and_cleanup(self, output_path: str = None):
        try:
            if self._doc:
                if output_path is None:
                    # 生成绝对路径
                    output_path = (self.input_path.parent / f"styled_{self.input_path.name}").resolve()
                else:
                    output_path = Path(output_path).resolve()
                
                # 确保输出目录存在
                output_path.parent.mkdir(parents=True, exist_ok=True)
                
                # 显式转换为 Windows 兼容的字符串路径
                self._doc.SaveAs(str(output_path))
                self._doc.Close()
                self._doc = None
                print(f"✓ 文档已保存到: {output_path}")
                
            if self._word:
                self._word.Quit()
                self._word = None
                
        except Exception as e:
            print(f"✗ 保存文档时出错: {e}")
            return None
        finally:
            # 删除临时目录
            try:
                shutil.rmtree(self._temp_dir, ignore_errors=True)
            except Exception:
                pass
                
        return output_path

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.save_and_cleanup()


# 示例用法
if __name__ == "__main__":
    try:
        with StyleApplier("input.docx", "template.docx") as applier:
            # 第一步：复制模板样式
            print("=" * 50)
            print("第一步：复制模板样式")
            print("=" * 50)
            applier.copy_template_styles()
            
            # 第二步：应用段落样式（注意使用 'style' 而不是 'to_set_style'）
            print("\n" + "=" * 50)
            print("第二步：应用段落样式")
            print("=" * 50)
            mapping = [
                {"index": 0, "style": "标题 1"},
                {"index": 1, "style": "正文"},
                {"index": 2, "style": "标题 2"},
                # ...更多映射
            ]
            applier.apply_paragraph_styles(mapping)
            
            # 可选：applier.apply_table_formats(...)
            # 最后自动保存并清理临时文件
            
    except FileNotFoundError as e:
        print(f"✗ 文件未找到: {e}")
    except Exception as e:
        print(f"✗ 程序执行出错: {e}")
