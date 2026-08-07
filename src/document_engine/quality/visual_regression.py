from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict


def compare_pdf(pdf: str | Path, baseline_pdf: str | Path | None = None, *, tolerance: float = 0.02) -> Dict[str, Any]:
    source = Path(pdf)
    if not source.exists():
        return {"schema_version": "visual-regression-report-v1", "status": "skipped", "reason": "PDF output is unavailable.", "issues": []}
    source_bytes = source.read_bytes()
    pages = len(re.findall(rb"/Type\s*/Page(?!s)\b", source_bytes))
    issues = []
    baseline = None
    if baseline_pdf and Path(baseline_pdf).exists():
        baseline_bytes = Path(baseline_pdf).read_bytes()
        baseline_pages = len(re.findall(rb"/Type\s*/Page(?!s)\b", baseline_bytes))
        baseline = {"page_count": baseline_pages, "sha256": f"sha256:{hashlib.sha256(baseline_bytes).hexdigest()}"}
        if pages != baseline_pages:
            issues.append({"code": "pdf_page_count_changed", "before": baseline_pages, "after": pages, "severity": "review", "blocking": False})
    thumbnails = _render_thumbnails(source)
    return {
        "schema_version": "visual-regression-report-v1",
        "status": "review_required" if issues else "passed",
        "backend": "pdftoppm" if thumbnails else "pdf-structure-only",
        "page_count": pages,
        "sha256": f"sha256:{hashlib.sha256(source_bytes).hexdigest()}",
        "baseline": baseline,
        "tolerance": tolerance,
        "thumbnail_count": len(thumbnails),
        "issues": issues,
    }


def _render_thumbnails(source: Path) -> list[str]:
    executable = shutil.which("pdftoppm")
    if not executable:
        return []
    with tempfile.TemporaryDirectory(prefix="wordformatter-visual-") as directory:
        prefix = Path(directory) / "page"
        completed = subprocess.run(
            [executable, "-png", "-r", "48", str(source), str(prefix)],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if completed.returncode != 0:
            return []
        return [path.name for path in sorted(Path(directory).glob("page-*.png"))]
