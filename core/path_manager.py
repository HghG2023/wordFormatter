from pathlib import Path
from typing import Dict, Optional


class PathManager:
    _root: Optional[Path] = None
    _output_base: Optional[Path] = None
    _overrides: Dict[str, Path] = {}

    _DEFAULT_PATHS = {
        "project_root": "",
        "tamplates": "FormatProcess/tamplates",
        "tamplate_docx": "FormatProcess/tamplates/tamplate.docx",
        "styles_json": "FormatProcess/tamplates/styles.json",
        "table_preset": "FormatProcess/presets/table_preset.json",
        "image_preset": "FormatProcess/presets/image_preset.json",
        "render_profile": "templates/enterprise_default.render.json",
        "ai_config": "StructuralAnalysis/AiRecog/config_ai.yaml",
        "test_dir": "test",
    }

    STAGE_EXT = {
        "extract": "json",
        "recognize": "json",
        "tree": "json",
        "render": "json",
        "render_report": "json",
        "render_errors": "json",
        "quality_report": "json",
        "quality_report_html": "html",
        "audit_log": "json",
        "batch_summary": "json",
        "styled": "docx",
        "pdf": "pdf",
        "log": "log",
        "summary": "json",
    }

    @classmethod
    def init(cls, root: Optional[str] = None, output_dir: Optional[str] = None):
        cls._root = Path(root).resolve() if root else cls._discover_root()

        if output_dir:
            cls._output_base = Path(output_dir).resolve()
        else:
            cls._output_base = cls._root / "output"

        cls._output_base.mkdir(parents=True, exist_ok=True)
        cls._overrides["project_root"] = cls._root

        (cls._output_base / "logs").mkdir(parents=True, exist_ok=True)

    @classmethod
    def _discover_root(cls) -> Path:
        candidate = Path.cwd()
        for _ in range(4):
            if (candidate / "main.py").exists():
                return candidate
            candidate = candidate.parent
        return Path.cwd()

    @classmethod
    def get(cls, key: str, *segments: str) -> Path:
        if key in cls._overrides:
            base = cls._overrides[key]
        elif key in cls._DEFAULT_PATHS:
            rel = cls._DEFAULT_PATHS[key]
            if not rel:
                base = cls._root
            else:
                base = cls._root / rel
        else:
            raise KeyError(f"Unknown path key: {key}")

        if segments:
            return base.joinpath(*segments)
        return base

    @classmethod
    def override(cls, key: str, path: str):
        cls._overrides[key] = Path(path).resolve()

    @classmethod
    def output_path(
        cls,
        input_file: Path,
        stage: str,
        timestamp: Optional[str] = None,
        output_dir: Optional[Path] = None,
    ) -> Path:
        if timestamp is None:
            from time import time
            timestamp = str(int(time.time() * 1000))[:11]

        stem = input_file.stem
        run_root = (output_dir or cls._output_base) / f"{stem}_{timestamp}"
        run_root.mkdir(parents=True, exist_ok=True)

        ext = cls.STAGE_EXT.get(stage, "json")
        if stage in ("styled", "pdf"):
            name = f"{stem}.{ext}"
        else:
            name = f"{stage}.{ext}"

        return run_root / name

    @classmethod
    def log_path(cls, timestamp: Optional[str] = None) -> Path:
        if timestamp is None:
            from time import time
            timestamp = str(int(time.time() * 1000))[:11]
        log_dir = cls._output_base / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        return log_dir / f"pipeline_{timestamp}.log"
