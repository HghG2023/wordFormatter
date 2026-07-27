"""Enterprise document structure recovery and automatic layout engine."""

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def _source_version() -> str | None:
    project_file = Path(__file__).resolve().parents[2] / "pyproject.toml"
    if not project_file.exists():
        return None
    in_project = False
    for raw_line in project_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line.startswith("["):
            in_project = line == "[project]"
        elif in_project and line.startswith("version") and "=" in line:
            return line.split("=", 1)[1].strip().strip("\"'")
    return None


try:
    __version__ = _source_version() or version("word-format-document-engine")
except PackageNotFoundError:  # Source checkout without an installed distribution.
    __version__ = "unknown"

