from __future__ import annotations

import argparse
import hashlib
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
    DEFAULT_FIELD_ALLOWLIST = ("TOC", "PAGE", "NUMPAGES")

    def available(self) -> tuple[bool, str]:
        available = platform.system() == "Windows" and importlib.util.find_spec("win32com.client") is not None
        return available, "pywin32 available" if available else "Windows and pywin32 are required"

    def finalize(
        self,
        docx_path: str | Path,
        *,
        timeout_seconds: int,
        export_pdf: bool,
        field_allowlist: tuple[str, ...] | list[str] | None = None,
    ) -> FinalizerResult:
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
            "--allowed-fields",
            ",".join(sorted({item.upper() for item in (field_allowlist or self.DEFAULT_FIELD_ALLOWLIST)})),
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


def _worker(
    docx_path: Path,
    result_path: Path,
    pdf_path: Path | None,
    allowed_fields: set[str] | None = None,
) -> int:
    events = []
    payload = {"status": "failed", "events": events}
    allowlist = {item.upper() for item in (allowed_fields or set(WordComFinalizer.DEFAULT_FIELD_ALLOWLIST))}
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
        field_results = []
        field_failures = 0
        for story_type in range(1, 18):
            try:
                story = document.StoryRanges(story_type)
            except Exception as exc:
                events.append({
                    "event": "story_scan", "status": "skipped", "story_type": story_type,
                    "reason": "story_unavailable", "error_type": type(exc).__name__,
                })
                continue
            story_index = 0
            while story is not None:
                story_index += 1
                for field_index in range(1, int(story.Fields.Count) + 1):
                    field = story.Fields(field_index)
                    try:
                        instruction = str(field.Code.Text or "").strip()
                        field_type = instruction.split(None, 1)[0].upper() if instruction else "UNKNOWN"
                        instruction_hash = hashlib.sha256(instruction.encode("utf-8")).hexdigest()
                        if field_type not in allowlist:
                            field_results.append({
                                "story_type": story_type, "story_index": story_index, "field_index": field_index,
                                "field_type": field_type, "instruction_hash": instruction_hash, "status": "skipped",
                                "reason": "not_allowlisted",
                            })
                        else:
                            field.Update()
                            field_results.append({
                                "story_type": story_type, "story_index": story_index, "field_index": field_index,
                                "field_type": field_type, "instruction_hash": instruction_hash, "status": "updated",
                            })
                    except Exception as exc:
                        field_failures += 1
                        field_results.append({
                            "story_type": story_type, "story_index": story_index, "field_index": field_index,
                            "status": "failed", "error_type": type(exc).__name__,
                        })
                story = story.NextStoryRange
        events.append({
            "event": "update_allowlisted_fields",
            "status": "failed" if field_failures else "passed",
            "duration_ms": round((time.perf_counter() - step) * 1000, 3),
            "allowlist": sorted(allowlist),
            "updated": sum(item["status"] == "updated" for item in field_results),
            "skipped": sum(item["status"] == "skipped" for item in field_results),
            "failed": field_failures,
            "fields": field_results,
        })
        if field_failures:
            raise RuntimeError(f"{field_failures} allowlisted field updates failed")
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
    parser.add_argument("--allowed-fields", default=",".join(WordComFinalizer.DEFAULT_FIELD_ALLOWLIST))
    args = parser.parse_args(argv)
    if not args.worker or not args.result:
        return 2
    allowlist = {item.strip().upper() for item in args.allowed_fields.split(",") if item.strip()}
    return _worker(Path(args.worker), Path(args.result), Path(args.pdf) if args.pdf else None, allowlist)


if __name__ == "__main__":
    raise SystemExit(_main())
