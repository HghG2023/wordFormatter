"""
ConvertPDF.py — 双向 PDF 转换器

基于 win32com (Microsoft Word) 实现：
  - docx → PDF: doc.SaveAs(path, FileFormat=17)
  - PDF → docx: word.Documents.Open(pdf).SaveAs(docx, FileFormat=16)

用法（独立脚本）：
    python FileProcess/ConvertPDF.py input.docx
    python FileProcess/ConvertPDF.py input.pdf -o output.docx
    python FileProcess/ConvertPDF.py --batch ./input_dir/ ./output_dir/

用法（嵌入）：
    from FileProcess.ConvertPDF import PDFConverter
    with PDFConverter("input.docx") as conv:
        pdf_path = conv.docx_to_pdf()
"""
import os
import sys
import argparse
from pathlib import Path
from typing import Optional, List
import win32com.client


class PDFConverter:
    """双向 PDF 转换器（基于 Microsoft Word COM）。"""

    def __init__(self, input_path: str, output_path: Optional[str] = None):
        """
        :param input_path:  源文件路径 (.docx 或 .pdf)
        :param output_path: 输出路径，None 时自动推算
        """
        self.input_path = Path(input_path).resolve()
        if not self.input_path.exists():
            raise FileNotFoundError(f"输入文件不存在: {input_path}")

        self.output_path: Optional[Path] = None
        if output_path:
            out = Path(output_path).resolve()
            out.parent.mkdir(parents=True, exist_ok=True)
            self.output_path = out

        self._word: Optional[win32com.client.Dispatch] = None
        self._doc: Optional[win32com.client.CDispatch] = None

    def _ensure_word(self):
        if self._word is None:
            self._word = win32com.client.Dispatch("Word.Application")
            self._word.Visible = False
            self._word.DisplayAlerts = False

    def _guess_output(self, ext: str) -> Path:
        if self.output_path:
            return self.output_path
        return self.input_path.with_suffix(ext)

    def docx_to_pdf(self) -> str:
        """docx → PDF，返回输出路径"""
        if self.input_path.suffix.lower() not in (".docx", ".doc"):
            raise ValueError(f"输入文件不是 Word 文档: {self.input_path}")

        output = self._guess_output(".pdf")
        output.parent.mkdir(parents=True, exist_ok=True)

        self._ensure_word()
        doc = self._word.Documents.Open(str(self.input_path))
        try:
            doc.SaveAs(str(output), FileFormat=17)
            return str(output)
        finally:
            doc.Close(SaveChanges=False)

    def pdf_to_docx(self) -> str:
        """PDF → docx，返回输出路径。Word 2013+ 内置转换，仅限文本型 PDF。"""
        if self.input_path.suffix.lower() != ".pdf":
            raise ValueError(f"输入文件不是 PDF: {self.input_path}")

        output = self._guess_output(".docx")
        output.parent.mkdir(parents=True, exist_ok=True)

        self._ensure_word()
        doc = self._word.Documents.Open(str(self.input_path))
        try:
            doc.SaveAs(str(output), FileFormat=16)
            return str(output)
        finally:
            doc.Close(SaveChanges=False)

    def convert(self) -> str:
        """根据输入文件扩展名自动识别方向并转换"""
        ext = self.input_path.suffix.lower()
        if ext in (".docx", ".doc"):
            return self.docx_to_pdf()
        elif ext == ".pdf":
            return self.pdf_to_docx()
        else:
            raise ValueError(f"不支持的文件格式: {ext}（仅接受 .docx/.doc/.pdf）")

    def close(self):
        try:
            if self._doc:
                self._doc.Close(SaveChanges=False)
                self._doc = None
        except Exception:
            pass
        try:
            if self._word:
                self._word.Quit()
                self._word = None
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    # ── 批量转换 ──

    @staticmethod
    def batch_convert(
        input_dir: str,
        output_dir: str,
        direction: str = "auto",
        recursive: bool = False,
    ) -> List[str]:
        """批量转换目录下的所有文件，返回输出路径列表。"""
        src = Path(input_dir).resolve()
        dst = Path(output_dir).resolve()
        dst.mkdir(parents=True, exist_ok=True)

        patterns = []
        if direction in ("auto", "docx2pdf"):
            patterns.append("*.docx")
        if direction in ("auto", "pdf2docx"):
            patterns.append("*.pdf")

        results: List[str] = []
        converter: Optional[PDFConverter] = None

        try:
            for pat in patterns:
                files = src.rglob(pat) if recursive else src.glob(pat)
                for f in sorted(files):
                    out = dst / f"{f.stem}.{'pdf' if pat == '*.docx' else 'docx'}"
                    converter = PDFConverter(str(f), str(out))
                    results.append(converter.convert())
                    converter.close()
                    converter = None
        finally:
            if converter:
                converter.close()

        return results

    # ── CLI ──

    @staticmethod
    def main(argv: Optional[List[str]] = None):
        parser = argparse.ArgumentParser(
            description="双向 PDF 转换器（基于 Microsoft Word）",
            formatter_class=argparse.RawDescriptionHelpFormatter,
            epilog=__doc__,
        )
        parser.add_argument("input", nargs="?", help="输入文件路径 (.docx/.pdf)")
        parser.add_argument("-o", "--output", help="输出文件路径")
        parser.add_argument("--batch", nargs=2, metavar=("INPUT_DIR", "OUTPUT_DIR"),
                            help="批量转换目录")
        parser.add_argument("--direction", choices=["auto", "docx2pdf", "pdf2docx"],
                            default="auto", help="批量转换方向")
        parser.add_argument("--recursive", action="store_true", help="递归子目录")

        args = parser.parse_args(argv)

        try:
            if args.batch:
                inp, out = args.batch
                results = PDFConverter.batch_convert(inp, out, args.direction, args.recursive)
                print(f"批量完成: {len(results)} 个文件")
                for r in results:
                    print(f"  {r}")
            elif args.input:
                with PDFConverter(args.input, args.output) as conv:
                    result = conv.convert()
                    print(f"转换完成: {result}")
            else:
                parser.print_help()
        except Exception as e:
            print(f"转换失败: {e}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    PDFConverter.main()
