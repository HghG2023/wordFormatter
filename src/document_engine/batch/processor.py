from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from document_engine.cli.main import process_one
from document_engine.utils.json_io import to_json_file


def process_batch(
    input_dir: str | Path,
    template: str | Path | None,
    output_dir: str | Path,
    mode: str = "inplace",
    template_type: str = "auto",
    recognition_mode: str = "ai_rules",
    template_repository: str | Path = "template_repository",
) -> Dict[str, Any]:
    source = Path(input_dir)
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    results: List[Dict[str, Any]] = []
    for path in sorted(source.iterdir()):
        if path.suffix.lower() not in {".docx", ".txt", ".md", ".markdown", ".json", ".pdf"}:
            continue
        try:
            result = process_one(
                path,
                template,
                target,
                mode=mode,
                template_type=template_type,
                recognition_mode=recognition_mode,
                template_repository=template_repository,
            )
            results.append(
                {
                    "input": str(path),
                    "status": result["status"],
                    "output": result["run_dir"],
                    "template_uid": result.get("template_uid"),
                    "anchor_mapping_path": result.get("anchor_mapping_path"),
                }
            )
        except Exception as exc:
            results.append({"input": str(path), "status": "failed", "error": str(exc)})
    summary = {
        "version": "batch-summary-v1",
        "total": len(results),
        "completed": sum(1 for result in results if result.get("status") != "failed"),
        "failed": sum(1 for result in results if result.get("status") == "failed"),
        "template_repository": str(template_repository),
        "results": results,
    }
    to_json_file(summary, target / "batch_summary.json")
    return summary
