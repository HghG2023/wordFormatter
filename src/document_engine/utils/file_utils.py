from __future__ import annotations

from datetime import datetime
from pathlib import Path


def ensure_dir(path: str | Path) -> Path:
    target = Path(path)
    target.mkdir(parents=True, exist_ok=True)
    return target


def safe_stem(path: str | Path) -> str:
    return Path(path).stem.replace(" ", "_")


def timestamped_run_dir(output_root: str | Path | None, input_path: str | Path) -> Path:
    root = Path(output_root or "output")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = f"{safe_stem(input_path)}_{timestamp}"
    candidate = root / base
    suffix = 1
    while candidate.exists():
        candidate = root / f"{base}_{suffix:02d}"
        suffix += 1
    candidate.mkdir(parents=True, exist_ok=False)
    return candidate
