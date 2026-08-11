from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Protocol


@dataclass
class FinalizerResult:
    backend: str
    status: str
    freshness: str
    available: bool
    duration_ms: float = 0.0
    backend_version: str = ""
    pdf_path: str | None = None
    capabilities: Dict[str, Any] = field(default_factory=dict)
    error: Dict[str, Any] | None = None
    warnings: list[Dict[str, Any]] = field(default_factory=list)
    events: list[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class FieldFinalizer(Protocol):
    name: str

    def available(self) -> tuple[bool, str]:
        ...

    def finalize(self, docx_path: str | Path, *, timeout_seconds: int, export_pdf: bool) -> FinalizerResult:
        ...
