from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from document_engine.contracts.job_manifest import EngineConfig
from document_engine.utils.json_io import to_json_file
from document_engine.workflow.process import process_document


def process_batch(
    input_dir: str | Path,
    template: str | Path | None,
    output_dir: str | Path,
    mode: str = "inplace",
    template_type: str = "auto",
    recognition_mode: str = "rules-only",
    template_repository: str | Path = "template_repository",
) -> Dict[str, Any]:
    source = Path(input_dir)
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    results: List[Dict[str, Any]] = []
    normalized_mode = {"rules": "rules-only", "ai_rules": "hybrid-permissive"}.get(recognition_mode, recognition_mode)
    provider_type = "rule-only" if normalized_mode == "rules-only" else "openai"
    config = EngineConfig(recognition_mode=normalized_mode, provider_type=provider_type, strictness="permissive")
    for path in sorted(source.iterdir()):
        if path.suffix.lower() != ".docx":
            if path.suffix.lower() in {".txt", ".md", ".markdown", ".json", ".pdf"}:
                results.append(
                    {
                        "input": str(path),
                        "status": "unsupported",
                        "error": {
                            "code": "UNSUPPORTED_INPUT",
                            "message": "The formal batch workflow accepts DOCX input only.",
                        },
                    }
                )
            continue
        try:
            if mode != "inplace":
                raise ValueError("The formal batch workflow supports inplace DOCX compilation only.")
            result = process_document(
                path,
                template,
                target,
                config=config,
                template_type=template_type,
                template_repository=template_repository,
            )
            results.append(
                {
                    "input": str(path),
                    "status": result["status"],
                    "output": str(Path(result["artifacts"]["run_result"]).parent),
                    "output_docx": result.get("output_docx"),
                    "template_uid": result.get("template_source", {}).get("template_uid"),
                }
            )
        except Exception as exc:
            results.append({"input": str(path), "status": "failed", "error": str(exc)})
    summary = {
        "version": "batch-summary-v1",
        "total": len(results),
        "completed": sum(1 for result in results if result.get("status") in {"passed", "review_required"}),
        "failed": sum(1 for result in results if result.get("status") in {"failed", "blocked"}),
        "unsupported": sum(1 for result in results if result.get("status") == "unsupported"),
        "template_repository": str(template_repository),
        "results": results,
    }
    to_json_file(summary, target / "batch_summary.json")
    return summary
