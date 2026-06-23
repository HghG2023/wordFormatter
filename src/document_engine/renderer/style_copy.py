from __future__ import annotations

import copy
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List

from FormatProcess.style_resolver import split_style_candidates


def copy_template_styles_into_docx(
    target_docx: str | Path,
    template_docx: str | Path | None,
    style_names: Iterable[str] | None = None,
) -> Dict[str, Any]:
    if not template_docx:
        return _report("skipped", None, "No template DOCX configured.", [], [], [], 0.0)
    started = time.perf_counter()
    target = Path(target_docx)
    template = Path(template_docx)
    names = _split_style_names(style_names or [])
    if not template.exists():
        return _report("failed", None, f"Template DOCX does not exist: {template}", [], names, names, time.perf_counter() - started)
    if not target.exists():
        return _report("failed", None, f"Target DOCX does not exist: {target}", [], names, names, time.perf_counter() - started)

    try:
        from FormatProcess.style_applier import StyleApplier

        with StyleApplier(str(target), str(template)) as applier:
            applier.copy_template_styles(names or None)
            saved = applier.save_and_cleanup(str(target))
        if saved:
            return _report("success", "word-com-or-style-applier-fallback", "", names, [], [], time.perf_counter() - started)
    except Exception as exc:
        fallback_report = _copy_styles_via_docx(target, template, names)
        fallback_report["previous_error"] = str(exc)
        fallback_report["duration_seconds"] = round(time.perf_counter() - started, 4)
        return fallback_report

    fallback_report = _copy_styles_via_docx(target, template, names)
    fallback_report["duration_seconds"] = round(time.perf_counter() - started, 4)
    return fallback_report


def _copy_styles_via_docx(target_docx: Path, template_docx: Path, style_names: List[str]) -> Dict[str, Any]:
    try:
        from docx import Document

        src_doc = Document(str(template_docx))
        dst_doc = Document(str(target_docx))
        ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        dst_styles = dst_doc.styles.element
        existing_ids = {style.get(f"{{{ns}}}styleId") for style in dst_styles.findall(f"{{{ns}}}style")}
        copied: List[str] = []
        missing: List[str] = []
        wanted = _wanted_names(style_names)
        matched: set[str] = set()

        for style in src_doc.styles.element.findall(f"{{{ns}}}style"):
            style_id = style.get(f"{{{ns}}}styleId")
            name_elem = style.find(f"{{{ns}}}name")
            display_name = name_elem.get(f"{{{ns}}}val") if name_elem is not None else style_id
            style_keys = {key for key in (style_id, display_name) if key}
            if wanted and not style_keys.intersection(wanted):
                continue
            if style_id not in existing_ids and style_id != "Normal":
                dst_styles.append(copy.deepcopy(style))
                existing_ids.add(style_id)
                copied.append(display_name or style_id)
                matched.update(style_keys)
            elif style_keys.intersection(wanted):
                copied.append(display_name or style_id)
                matched.update(style_keys)

        for name in style_names:
            candidates = split_style_candidates(name)
            if not any(candidate in matched for candidate in candidates):
                missing.append(name)

        dst_doc.save(str(target_docx))
        return _report(
            "success" if not missing else "partial",
            "python-docx-styles-xml",
            "" if not missing else "Some requested styles were not found in template DOCX.",
            copied,
            missing,
            missing,
            0.0,
        )
    except Exception as exc:
        return _report("failed", "python-docx-styles-xml", str(exc), [], style_names, style_names, 0.0)


def _split_style_names(values: Iterable[str]) -> List[str]:
    names: List[str] = []
    for value in values:
        for text in split_style_candidates(value):
            if text and text not in names:
                names.append(text)
    return names


def _wanted_names(style_names: List[str]) -> set[str]:
    wanted: set[str] = set()
    for name in style_names:
        wanted.update(split_style_candidates(name))
    return wanted


def _report(
    status: str,
    backend: str | None,
    message: str,
    copied_styles: List[str],
    failed_styles: List[str],
    missing_candidates: List[str],
    duration_seconds: float,
) -> Dict[str, Any]:
    return {
        "status": status,
        "backend": backend,
        "message": message,
        "copied_styles": copied_styles,
        "failed_styles": failed_styles,
        "missing_candidates": missing_candidates,
        "duration_seconds": round(duration_seconds, 4),
    }
