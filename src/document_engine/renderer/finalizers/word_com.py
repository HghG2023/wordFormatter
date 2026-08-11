from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .base import FinalizerResult


class WordComFinalizer:
    name = "word_com"

    def available(self) -> tuple[bool, str]:
        available = platform.system() == "Windows" and importlib.util.find_spec("win32com.client") is not None
        return available, "pywin32 available" if available else "Windows and pywin32 are required"

    def finalize(self, docx_path: str | Path, *, timeout_seconds: int, export_pdf: bool) -> FinalizerResult:
        started = time.perf_counter()
        available, reason = self.available()
        if not available:
            return FinalizerResult(self.name, "failed", "failed", False, error={"code": "WORD_COM_UNAVAILABLE", "message": reason})
        source = Path(docx_path).resolve()
        result_fd, result_name = tempfile.mkstemp(prefix="wordformatter-com-", suffix=".json")
        os.close(result_fd)
        result_file = Path(result_name)
        pdf_path = source.with_suffix(".pdf") if export_pdf else None
        command = [
            sys.executable,
            "-m",
            "document_engine.renderer.finalizers.word_com",
            "--worker",
            str(source),
            "--result",
            str(result_file),
        ]
        if pdf_path:
            command.extend(["--pdf", str(pdf_path)])
        try:
            completed = subprocess.run(command, capture_output=True, text=True, timeout=timeout_seconds, check=False)
            payload = json.loads(result_file.read_text(encoding="utf-8")) if result_file.exists() and result_file.stat().st_size else {}
            if completed.returncode != 0 or payload.get("status") != "fresh":
                return FinalizerResult(
                    self.name,
                    "failed",
                    "failed",
                    True,
                    duration_ms=round((time.perf_counter() - started) * 1000, 3),
                    backend_version=str(payload.get("word_version", "")),
                    error={"code": str(payload.get("error_code", "WORD_COM_FAILED")), "message": str(payload.get("message", "Word COM worker failed."))},
                    warnings=[{"code": "worker_stderr_suppressed", "message": "Worker diagnostics are intentionally not copied into normal logs."}] if completed.stderr else [],
                    events=list(payload.get("events", [])),
                )
            return FinalizerResult(
                self.name,
                "fresh",
                "fresh",
                True,
                duration_ms=round((time.perf_counter() - started) * 1000, 3),
                backend_version=str(payload.get("word_version", "")),
                pdf_path=str(pdf_path) if pdf_path and pdf_path.exists() else None,
                capabilities={"refreshes_fields": True, "repaginates": True, "exports_pdf": export_pdf, "word_pagination": True, "isolated_subprocess": True},
                events=list(payload.get("events", [])),
            )
        except subprocess.TimeoutExpired:
            return FinalizerResult(
                self.name,
                "failed",
                "failed",
                True,
                duration_ms=round((time.perf_counter() - started) * 1000, 3),
                error={"code": "WORD_COM_TIMEOUT", "message": f"Word COM worker exceeded {timeout_seconds} seconds."},
                warnings=[{"code": "conservative_process_cleanup", "message": "No global Word process was killed; an administrator should inspect an orphan only if Word did not exit itself."}],
            )
        finally:
            result_file.unlink(missing_ok=True)


def _worker(docx_path: Path, result_path: Path, pdf_path: Path | None) -> int:
    events = []
    payload = {"status": "failed", "events": events}
    word = None
    document = None
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        step = time.perf_counter()
        document = word.Documents.Open(str(docx_path), ReadOnly=False, AddToRecentFiles=False, Visible=False)
        events.append({"event": "open", "status": "passed", "duration_ms": round((time.perf_counter() - step) * 1000, 3)})
        step = time.perf_counter()
        for story_type in range(1, 18):
            try:
                story = document.StoryRanges(story_type)
                while story is not None:
                    story.Fields.Update()
                    story = story.NextStoryRange
            except Exception:
                continue
        events.append({"event": "update_story_fields", "status": "passed", "duration_ms": round((time.perf_counter() - step) * 1000, 3)})
        step = time.perf_counter()
        document.Fields.Update()
        events.append({"event": "update_fields", "status": "passed", "duration_ms": round((time.perf_counter() - step) * 1000, 3)})
        step = time.perf_counter()
        for index in range(1, document.TablesOfContents.Count + 1):
            document.TablesOfContents(index).Update()
        events.append({"event": "update_toc", "status": "passed", "duration_ms": round((time.perf_counter() - step) * 1000, 3)})
        step = time.perf_counter()
        document.Repaginate()
        events.append({"event": "repaginate", "status": "passed", "duration_ms": round((time.perf_counter() - step) * 1000, 3)})
        step = time.perf_counter()
        document.Save()
        events.append({"event": "save", "status": "passed", "duration_ms": round((time.perf_counter() - step) * 1000, 3)})
        if pdf_path is not None:
            step = time.perf_counter()
            document.ExportAsFixedFormat(str(pdf_path), 17)
            events.append({"event": "export_pdf", "status": "passed", "duration_ms": round((time.perf_counter() - step) * 1000, 3)})
        payload = {"status": "fresh", "word_version": str(word.Version), "events": events}
        return_code = 0
    except Exception as exc:
        events.append({"event": "worker_failed", "status": "failed", "error_type": type(exc).__name__, "error_code": "WORD_COM_FAILED"})
        payload = {"status": "failed", "error_code": "WORD_COM_FAILED", "message": str(exc), "error_type": type(exc).__name__, "events": events}
        return_code = 1
    finally:
        if document is not None:
            try:
                document.Close(SaveChanges=False)
            except Exception:
                pass
        if word is not None:
            try:
                word.Quit()
            except Exception:
                pass
        try:
            import pythoncom

            pythoncom.CoUninitialize()
        except Exception:
            pass
        result_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return return_code


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker")
    parser.add_argument("--result")
    parser.add_argument("--pdf")
    args = parser.parse_args(argv)
    if not args.worker or not args.result:
        return 2
    return _worker(Path(args.worker), Path(args.result), Path(args.pdf) if args.pdf else None)


if __name__ == "__main__":
    raise SystemExit(_main())
