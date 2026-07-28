"""Repeatable benchmark for the refinement planning and apply pipeline.

The default fixture models 1,000 page-sized body blocks and approximately
2 MiB of visible text.  Page breaks make the workload reproducible without
requiring Microsoft Word pagination during the benchmark.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from docx import Document
from docx.enum.text import WD_BREAK

from document_engine.contracts.job_manifest import EngineConfig
from document_engine.utils.json_io import from_json_file
from document_engine.workflow.process import process_document


TEMPLATE = ROOT / "examples" / "enterprise" / "template_package"


def build_document(path: Path, page_count: int, target_chars: int) -> dict[str, int]:
    document = Document()
    per_page = max(80, target_chars // max(page_count, 1))
    seed = "Deterministic enterprise refinement benchmark content. "
    visible_chars = 0
    for index in range(page_count):
        if index % 25 == 0:
            heading = document.add_paragraph(f"{index // 25 + 1}. Benchmark section", style="Heading 1")
            visible_chars += len(heading.text)
        text = (seed * (per_page // len(seed) + 1))[:per_page]
        paragraph = document.add_paragraph(f"Page {index + 1:04d}: {text}")
        visible_chars += len(paragraph.text)
        if index + 1 < page_count:
            paragraph.add_run().add_break(WD_BREAK.PAGE)
        if index % 100 == 0:
            table = document.add_table(rows=2, cols=3)
            table.cell(0, 0).text = "Metric"
            table.cell(0, 1).text = "Page"
            table.cell(0, 2).text = "Value"
            table.cell(1, 0).text = "checkpoint"
            table.cell(1, 1).text = str(index + 1)
            table.cell(1, 2).text = "stable"
    document.save(path)
    return {"page_blocks": page_count, "visible_chars": visible_chars, "file_bytes": path.stat().st_size}


def benchmark(page_count: int, target_chars: int, root: Path) -> dict:
    input_path = root / "refinement_benchmark.docx"
    fixture = build_document(input_path, page_count, target_chars)
    config = EngineConfig(
        recognition_mode="rules-only",
        provider_type="rule-only",
        strictness="permissive",
        refinement={
            "enabled": True,
            "mode": "apply",
            "field_update": {
                "backend": "none",
                "fallback": "none",
                "require_fresh_results": False,
                "timeout_seconds": 120,
                "export_pdf": False,
            },
            "quality": {"render_pdf": False, "visual_regression": False},
        },
    )
    tracemalloc.start()
    started = time.perf_counter()
    result = process_document(
        input_path,
        TEMPLATE,
        root / "output",
        config=config,
        template_type="docx-bundle",
    )
    total_ms = round((time.perf_counter() - started) * 1000, 3)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    workspace = Path(result["artifacts"]["run_result"]).parent
    plan = from_json_file(workspace / "document_refinement_plan.json")
    prepare_metrics = from_json_file(workspace / "prepare_metrics.json")
    render_report = from_json_file(workspace / "render_execution_report.json")
    return {
        **fixture,
        "status": result["status"],
        "total_ms": total_ms,
        "peak_python_memory_mib": round(peak / 1024 / 1024, 3),
        "intent_count": len(plan.get("intents", [])),
        "review_count": len(plan.get("review_items", [])),
        "operation_count": len(render_report.get("operations", [])),
        "failed_operation_count": result.get("failed_operation_count"),
        "prepare_metrics": prepare_metrics,
        "performance": result.get("performance", {}),
        "content_integrity": result.get("content_integrity", {}),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pages", type=int, default=1000)
    parser.add_argument("--target-chars", type=int, default=2 * 1024 * 1024)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="wordformatter-refinement-benchmark-") as temp:
        record = benchmark(args.pages, args.target_chars, Path(temp))
    payload = {
        "schema_version": "refinement-performance-baseline-v1",
        "environment": {
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "measurement": "tracemalloc peak covers Python-managed allocations",
        },
        "record": record,
    }
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if record["status"] in {"passed", "review_required"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
