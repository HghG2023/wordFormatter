import argparse
import asyncio
import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from FileProcess import DocxExtractor, DocumentModeDetector, PDFConverter
from FormatProcess import StyleApplier
from FormatProcess.post_processor import DocumentPostProcessor
from QualityProcess import build_quality_report_from_files, write_quality_report
from RenderProcess import build_render_tree_from_file, legacy_mapping_from_render_tree, render_to_docx
from StructuralAnalysis import structuralmatch
from StructuralAnalysis.build_tree import build_document_tree_from_file
from StructuralAnalysis.matcher import rule_only_decider
from core import get_11digit_timestamp, load_styles, read_json, wait_for_file_ready
from core.logger import PipelineLogger, get_logger
from core.path_manager import PathManager


logger = get_logger("Pipeline")


SUPPORTED_INPUT_SUFFIXES = {".docx"}


@dataclass
class PipelineOptions:
    output_dir: Optional[Path] = None
    render_profile: Optional[Path] = None
    template_docx: Optional[Path] = None
    use_ai: bool = False
    export_pdf: bool = True
    continue_on_render_error: bool = True


@dataclass
class PipelineResult:
    input_file: str
    run_dir: str
    status: str
    started_at: str
    finished_at: str
    artifacts: Dict[str, Optional[str]] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def process_document(file_path: str, output_json_path: str) -> bool:
    logger.info("Extracting document: %s", file_path)
    try:
        with DocxExtractor(file_path) as extractor:
            snapshot = extractor.extract_snapshot()
    except Exception as exc:
        logger.error("Document extraction failed: %s", exc)
        return False

    mode = DocumentModeDetector.detect(snapshot)
    snapshot.metadata.mode = mode

    with open(output_json_path, "w", encoding="utf-8") as f:
        json.dump(snapshot.to_dict(), f, ensure_ascii=False, indent=2)

    logger.info(
        "Extraction completed: mode=%s paragraphs=%d tables=%d images=%d",
        mode,
        snapshot.metadata.total_paragraphs,
        snapshot.metadata.total_tables,
        snapshot.metadata.total_images,
    )
    return True


def recognize_document(file_path: str, output_json_file: str, use_ai: bool = False):
    decider = None if use_ai else rule_only_decider
    return structuralmatch(file_path, output_json_file, decider=decider)


async def run_pipeline(inputfilepath: Path, options: Optional[PipelineOptions] = None) -> PipelineResult:
    options = options or PipelineOptions()
    input_file = Path(inputfilepath).resolve()
    started_at = datetime.now(timezone.utc).isoformat()
    timestamp = get_11digit_timestamp()

    if not input_file.exists():
        finished_at = datetime.now(timezone.utc).isoformat()
        return PipelineResult(
            input_file=str(input_file),
            run_dir="",
            status="failed",
            started_at=started_at,
            finished_at=finished_at,
            errors=[f"Input file does not exist: {input_file}"],
        )

    run_output_dir = options.output_dir.resolve() if options.output_dir else None
    extract_file = PathManager.output_path(input_file, "extract", timestamp, run_output_dir)
    run_dir = extract_file.parent
    recognize_file = PathManager.output_path(input_file, "recognize", timestamp, run_output_dir)
    tree_file = PathManager.output_path(input_file, "tree", timestamp, run_output_dir)
    render_file = PathManager.output_path(input_file, "render", timestamp, run_output_dir)
    render_report_file = PathManager.output_path(input_file, "render_report", timestamp, run_output_dir)
    render_errors_file = PathManager.output_path(input_file, "render_errors", timestamp, run_output_dir)
    quality_report_file = PathManager.output_path(input_file, "quality_report", timestamp, run_output_dir)
    quality_html_file = PathManager.output_path(input_file, "quality_report_html", timestamp, run_output_dir)
    audit_log_file = PathManager.output_path(input_file, "audit_log", timestamp, run_output_dir)
    styled_file = PathManager.output_path(input_file, "styled", timestamp, run_output_dir)
    pdf_file = PathManager.output_path(input_file, "pdf", timestamp, run_output_dir)

    render_profile = options.render_profile or PathManager.get("render_profile")
    template_docx = options.template_docx or PathManager.get("tamplate_docx")
    errors: List[str] = []
    output_docx: Optional[Path] = None
    output_pdf: Optional[Path] = None

    logger.info("========== Start pipeline: %s ==========", input_file.name)

    try:
        PipelineLogger.set_stage("Extract")
        if not process_document(str(input_file), str(extract_file)):
            raise RuntimeError("Extraction failed")
        wait_for_file_ready(extract_file)

        PipelineLogger.set_stage("Recognize")
        await recognize_document(str(extract_file), str(recognize_file), use_ai=options.use_ai)
        wait_for_file_ready(recognize_file)

        PipelineLogger.set_stage("BuildTree")
        build_document_tree_from_file(str(recognize_file), str(tree_file))
        wait_for_file_ready(tree_file)

        PipelineLogger.set_stage("BuildRenderTree")
        build_render_tree_from_file(str(tree_file), str(render_profile), str(render_file))
        wait_for_file_ready(render_file)

        PipelineLogger.set_stage("Render")
        rendered_by_word_renderer = False
        try:
            output_docx = render_to_docx(
                str(render_file),
                str(input_file),
                str(styled_file),
                report_path=str(render_report_file),
                errors_path=str(render_errors_file),
            )
            rendered_by_word_renderer = True
            logger.info("WordRenderer completed: %s", output_docx)
        except Exception as exc:
            errors.append(f"WordRenderer failed: {exc}")
            logger.warning("WordRenderer failed; falling back to StyleApplier: %s", exc)
            if not options.continue_on_render_error:
                raise

        if not rendered_by_word_renderer:
            with StyleApplier(str(input_file), str(template_docx)) as applier:
                applier.copy_template_styles(style_names=[v[0] for v in load_styles().values()])
                mapping = legacy_mapping_from_render_tree(read_json(str(render_file)))
                applier.apply_paragraph_styles_V3(mapping)
                output_docx = applier.save_and_cleanup(str(styled_file))

        PipelineLogger.set_stage("PostProcess")
        if output_docx and os.path.exists(str(output_docx)):
            with DocumentPostProcessor(str(output_docx)) as processor:
                processor.format_tables(str(PathManager.get("table_preset")))
                processor.format_images(str(PathManager.get("image_preset")))

        PipelineLogger.set_stage("PDF")
        if options.export_pdf and output_docx and os.path.exists(str(output_docx)):
            try:
                with PDFConverter(str(output_docx), str(pdf_file)) as conv:
                    conv.docx_to_pdf()
                output_pdf = pdf_file
            except Exception as exc:
                errors.append(f"PDF export failed: {exc}")
                logger.warning("PDF export failed; continuing: %s", exc)

        status = "completed_with_warnings" if errors else "completed"
    except Exception as exc:
        errors.append(str(exc))
        status = "failed"
        logger.error("Pipeline failed: %s", exc)

    finished_at = datetime.now(timezone.utc).isoformat()
    artifacts = {
        "raw_document": extract_file,
        "recognize": recognize_file,
        "document_tree": tree_file,
        "render_tree": render_file,
        "render_report": render_report_file,
        "render_errors": render_errors_file,
        "styled_docx": output_docx or styled_file,
        "pdf": output_pdf,
    }
    quality_report = build_quality_report_from_files(artifacts, started_at=started_at, finished_at=finished_at)
    if status == "failed":
        quality_report["status"] = "blocked"
        quality_report["issues"].append(
            {
                "severity": "error",
                "code": "pipeline_failed",
                "node_id": None,
                "message": errors[-1] if errors else "Pipeline failed.",
            }
        )
        quality_report["issue_count"] = len(quality_report["issues"])
        quality_report["blocking_issue_count"] = quality_report.get("blocking_issue_count", 0) + 1

    write_quality_report(quality_report, quality_report_file, quality_html_file)
    audit_log_file.write_text(
        json.dumps(
            {
                "version": "audit-log-v1",
                "input_file": str(input_file),
                "started_at": started_at,
                "finished_at": finished_at,
                "status": status,
                "use_ai": options.use_ai,
                "export_pdf": options.export_pdf,
                "errors": errors,
                "quality_status": quality_report.get("status"),
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    artifact_strings = {
        **{name: str(path) if path else None for name, path in artifacts.items()},
        "quality_report": str(quality_report_file),
        "quality_report_html": str(quality_html_file),
        "audit_log": str(audit_log_file),
    }

    logger.info("========== Pipeline finished: %s ==========", status)
    return PipelineResult(
        input_file=str(input_file),
        run_dir=str(run_dir),
        status=status,
        started_at=started_at,
        finished_at=finished_at,
        artifacts=artifact_strings,
        errors=errors,
    )


async def run_batch(input_dir: Path, options: PipelineOptions) -> List[PipelineResult]:
    files = [
        path
        for path in sorted(Path(input_dir).iterdir())
        if path.is_file() and path.suffix.lower() in SUPPORTED_INPUT_SUFFIXES and not path.name.startswith("~$")
    ]
    results: List[PipelineResult] = []
    for file_path in files:
        results.append(await run_pipeline(file_path, options))

    summary_path = PathManager.output_path(Path(input_dir), "batch_summary", get_11digit_timestamp(), options.output_dir)
    write_batch_summary(results, summary_path)
    logger.info("Batch summary written: %s", summary_path)
    return results


def write_batch_summary(results: List[PipelineResult], output_path: Path) -> None:
    payload = {
        "version": "batch-summary-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total": len(results),
        "completed": sum(1 for result in results if result.status == "completed"),
        "completed_with_warnings": sum(1 for result in results if result.status == "completed_with_warnings"),
        "failed": sum(1 for result in results if result.status == "failed"),
        "results": [result.to_dict() for result in results],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


async def run_test(inputfilepath):
    return await run_pipeline(Path(inputfilepath), PipelineOptions())


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Intelligent document recovery and layout engine V1.")
    parser.add_argument("input", nargs="?", help="Input .docx file, or input directory when --batch is used.")
    parser.add_argument("--batch", action="store_true", help="Process every .docx file in the input directory.")
    parser.add_argument("--output-dir", help="Directory for stage artifacts and final files.")
    parser.add_argument("--render-profile", help="Render profile JSON path.")
    parser.add_argument("--template-docx", help="Template DOCX path for fallback style rendering.")
    parser.add_argument("--use-ai", action="store_true", help="Enable AI-assisted structure recognition.")
    parser.add_argument("--skip-pdf", action="store_true", help="Do not export PDF.")
    parser.add_argument("--fail-fast-render", action="store_true", help="Do not fall back when WordRenderer fails.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    root = Path(__file__).resolve().parent
    PathManager.init(root=root, output_dir=args.output_dir)
    PipelineLogger.init(log_dir=str(PathManager.get("project_root") / "output" / "logs"))

    options = PipelineOptions(
        output_dir=Path(args.output_dir).resolve() if args.output_dir else None,
        render_profile=Path(args.render_profile).resolve() if args.render_profile else None,
        template_docx=Path(args.template_docx).resolve() if args.template_docx else None,
        use_ai=args.use_ai,
        export_pdf=not args.skip_pdf,
        continue_on_render_error=not args.fail_fast_render,
    )

    default_input = PathManager.get("test_dir", "research_case_test_document_unformatted.docx")
    target = Path(args.input).resolve() if args.input else default_input

    if args.batch:
        if not target.is_dir():
            logger.error("Batch input must be a directory: %s", target)
            return 2
        results = asyncio.run(run_batch(target, options))
        return 1 if any(result.status == "failed" for result in results) else 0

    result = asyncio.run(run_pipeline(target, options))
    print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
    return 0 if result.status != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
