from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .base import FinalizerResult


class LibreOfficeFinalizer:
    name = "libreoffice"

    def available(self) -> tuple[bool, str]:
        executable = shutil.which("soffice") or shutil.which("libreoffice")
        return bool(executable), executable or "LibreOffice executable was not found"

    def finalize(self, docx_path: str | Path, *, timeout_seconds: int, export_pdf: bool) -> FinalizerResult:
        started = time.perf_counter()
        available, executable = self.available()
        if not available:
            return FinalizerResult(self.name, "failed", "failed", False, error={"code": "LIBREOFFICE_UNAVAILABLE", "message": executable})
        source = Path(docx_path).resolve()
        try:
            version = subprocess.run([executable, "--version"], capture_output=True, text=True, timeout=15, check=False).stdout.strip()
            with tempfile.TemporaryDirectory(prefix="wordformatter-lo-") as directory:
                root = Path(directory)
                input_root = root / "source"
                output_root = root / "output"
                input_root.mkdir()
                output_root.mkdir()
                input_copy = input_root / "input.docx"
                shutil.copy2(source, input_copy)
                completed = subprocess.run(
                    [executable, "--headless", "--convert-to", "docx", "--outdir", str(output_root), str(input_copy)],
                    capture_output=True,
                    text=True,
                    timeout=timeout_seconds,
                    check=False,
                )
                output = output_root / "input.docx"
                if completed.returncode != 0 or not output.exists():
                    return FinalizerResult(self.name, "failed", "failed", True, duration_ms=round((time.perf_counter() - started) * 1000, 3), backend_version=version, error={"code": "LIBREOFFICE_FAILED", "message": "LibreOffice conversion failed."})
                shutil.copy2(output, source)
                pdf_path = None
                if export_pdf:
                    pdf_result = subprocess.run(
                        [executable, "--headless", "--convert-to", "pdf", "--outdir", str(source.parent), str(source)],
                        capture_output=True,
                        text=True,
                        timeout=timeout_seconds,
                        check=False,
                    )
                    candidate = source.with_suffix(".pdf")
                    if pdf_result.returncode == 0 and candidate.exists():
                        pdf_path = str(candidate)
            return FinalizerResult(
                self.name,
                "fresh",
                "fresh",
                True,
                duration_ms=round((time.perf_counter() - started) * 1000, 3),
                backend_version=version,
                pdf_path=pdf_path,
                capabilities={"refreshes_fields": True, "repaginates": True, "exports_pdf": export_pdf, "word_pagination": False},
                warnings=[{"code": "pagination_backend_difference", "message": "LibreOffice pagination is not asserted to equal Microsoft Word pagination."}],
            )
        except subprocess.TimeoutExpired:
            return FinalizerResult(self.name, "failed", "failed", True, duration_ms=round((time.perf_counter() - started) * 1000, 3), error={"code": "LIBREOFFICE_TIMEOUT", "message": f"LibreOffice exceeded {timeout_seconds} seconds."})
