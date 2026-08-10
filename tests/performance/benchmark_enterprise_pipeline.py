"""Repeatable local benchmark for the first enterprise DOCX pipeline.

Run from the repository root with the existing Python environment:
    $env:PYTHONPATH='src'
    python tests/performance/benchmark_enterprise_pipeline.py --output output/benchmarks/enterprise_pipeline.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import tempfile
import time
import tracemalloc

from docx import Document

from document_engine.contracts.job_manifest import EngineConfig
from document_engine.utils.json_io import from_json_file
from document_engine.workflow.process import process_document


ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "examples" / "enterprise" / "template_package"


def build_document(path: Path, paragraph_count: int) -> None:
    document = Document()
    document.add_paragraph(f"Performance benchmark {paragraph_count}", style="Title")
    for index in range(paragraph_count - 1):
        if index % 250 == 0:
            document.add_paragraph(f"{index // 250 + 1}. Benchmark section", style="Heading 1")
        else:
            document.add_paragraph(f"Benchmark paragraph {index:06d}: deterministic enterprise pipeline input.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Metric"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Paragraphs"
    table.cell(1, 1).text = str(paragraph_count)
    document.save(path)


def benchmark(paragraph_count: int, root: Path) -> dict:
    input_path = root / f"benchmark_{paragraph_count}.docx"
    build_document(input_path, paragraph_count)
    config = EngineConfig(recognition_mode="rules-only", provider_type="rule-only", strictness="strict")
    tracemalloc.start()
    started = time.perf_counter()
    result = process_document(input_path, TEMPLATE, root / f"output_{paragraph_count}", config=config, template_type="docx-bundle")
    total_ms = round((time.perf_counter() - started) * 1000, 3)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    workspace = Path(result["artifacts"]["run_result"]).parent
    prepare = from_json_file(workspace / "prepare_metrics.json")
    performance = result.get("performance", {})
    return {
        "paragraph_count": paragraph_count,
        "status": result["status"],
        "total_ms": total_ms,
        "extract_ms": prepare.get("extract_ms"),
        "feature_ms": prepare.get("feature_ms"),
        "rules_ms": prepare.get("rules_ms"),
        "resolver_ms": performance.get("resolver_ms"),
        "tree_ms": performance.get("tree_ms"),
        "render_tree_ms": performance.get("render_tree_ms"),
        "docx_compile_ms": performance.get("docx_compile_ms"),
        "peak_python_memory_mib": round(peak / 1024 / 1024, 3),
        "failed_operations": result.get("failed_operation_count"),
        "content_integrity": result.get("content_integrity"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", nargs="+", type=int, default=[1000, 5000])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="wordformatter-benchmark-") as temp:
        records = [benchmark(size, Path(temp)) for size in args.sizes]
    payload = {
        "schema_version": "performance-baseline-v1",
        "environment": "local Python; tracemalloc peak covers Python-managed allocations",
        "records": records,
    }
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
