from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Dict, Iterable, List


def copy_template_styles_into_docx(
    target_docx: str | Path,
    template_docx: str | Path | None,
    style_names: Iterable[str] | None = None,
) -> Dict[str, Any]:
    if not template_docx:
        return {"status": "skipped", "backend": None, "message": "No template DOCX configured.", "copied_styles": [], "failed_styles": []}
    target = Path(target_docx)
    template = Path(template_docx)
    names = _split_style_names(style_names or [])
    if not template.exists():
        return {"status": "failed", "backend": None, "message": f"Template DOCX does not exist: {template}", "copied_styles": [], "failed_styles": names}

    try:
        from FormatProcess.style_applier import StyleApplier

        with StyleApplier(str(target), str(template)) as applier:
            applier.copy_template_styles(names or None)
            saved = applier.save_and_cleanup(str(target))
        if saved:
            return {"status": "success", "backend": "word-com-or-style-applier-fallback", "message": "", "copied_styles": names, "failed_styles": []}
    except Exception as exc:
        fallback_report = _copy_styles_via_docx(target, template, names)
        fallback_report["previous_error"] = str(exc)
        return fallback_report

    return _copy_styles_via_docx(target, template, names)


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
        wanted = set(style_names)

        for style in src_doc.styles.element.findall(f"{{{ns}}}style"):
            style_id = style.get(f"{{{ns}}}styleId")
            name_elem = style.find(f"{{{ns}}}name")
            display_name = name_elem.get(f"{{{ns}}}val") if name_elem is not None else style_id
            if wanted and style_id not in wanted and display_name not in wanted:
                continue
            if style_id not in existing_ids and style_id != "Normal":
                dst_styles.append(copy.deepcopy(style))
                existing_ids.add(style_id)
                copied.append(display_name or style_id)
            elif display_name in wanted or style_id in wanted:
                copied.append(display_name or style_id)

        for name in style_names:
            if name not in copied and name not in existing_ids:
                missing.append(name)

        dst_doc.save(str(target_docx))
        return {
            "status": "success" if not missing else "partial",
            "backend": "python-docx-styles-xml",
            "message": "" if not missing else "Some requested styles were not found in template DOCX.",
            "copied_styles": copied,
            "failed_styles": missing,
        }
    except Exception as exc:
        return {"status": "failed", "backend": "python-docx-styles-xml", "message": str(exc), "copied_styles": [], "failed_styles": style_names}


def _split_style_names(values: Iterable[str]) -> List[str]:
    names: List[str] = []
    for value in values:
        for part in str(value).replace("，", ",").split(","):
            text = part.strip()
            if text and text not in names:
                names.append(text)
    return names

