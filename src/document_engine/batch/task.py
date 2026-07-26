from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class BatchTask:
    input_path: Path
    output_dir: Path
    status: str = "pending"
    message: str = ""

