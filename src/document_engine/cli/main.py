from __future__ import annotations

import argparse
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from document_engine.quality.checker import QualityChecker
from document_engine.quality.report import write_quality_report
from document_engine.raw.extractor import extract_raw_document
from document_engine.raw.serializer import save_raw_document
from document_engine.recognition.llm_fallback import AIRecognitionError
from document_engine.recognition.recognizer import recognize_document, save_recognition
from document_engine.renderer.word_renderer import render_word
from document_engine.render_tree.builder import build_render_tree
from document_engine.render_tree.serializer import save_render_tree
from document_engine.template.loader import DEFAULT_TEMPLATE_PROFILE, load_template_bundle
from document_engine.template_style.builder import DEFAULT_REQUIRED_SEMANTIC_IDS, build_template_anchors
from document_engine.tree.builder import build_document_tree
from document_engine.tree.serializer import save_document_tree
from document_engine.utils.file_utils import ensure_dir, timestamped_run_dir
from document_engine.utils.json_io import to_json_file


def process_one(
    input_path: str | Path,
    template: str | Path | None = None,
    output: str | Path | None = None,
    mode: str = "inplace",
    template_type: str = "auto",
    recognition_mode: str = "rules",
    output_docx: bool = True,
    output_pdf: bool = False,
    save_intermediate: bool = True,
    enable_review: bool = False,
    debug: bool = False,
    delivery: str | Path | None = None,
    template_repository: str | Path = "template_repository",
) -> Dict[str, Any]:
    started_at = datetime.now(timezone.utc).isoformat()
    source = Path(input_path)
    output_dir = timestamped_run_dir(output, source)
    audit_log = []
    status = "completed"
    artifacts: Dict[str, Any] = {}
    delivery_copies = []
    styled_docx = output_dir / "styled.docx"
    render_report: Dict[str, Any] = {"version": "render-report-v1", "mode": mode, "operations": []}
    quality_report: Dict[str, Any] | None = None
    template_bundle = None
    recognition: Dict[str, Any] | None = None
    ai_status_result: Dict[str, Any] = {"mode": recognition_mode, "status": "not_started"}

    try:
        template_bundle = load_template_bundle(template, template_type=template_type, project_root=Path.cwd(), template_repository=template_repository)
        profile = template_bundle.profile

        raw_document = extract_raw_document(source)
        recognition = recognize_document(raw_document, recognition_mode=recognition_mode)
        ai_status_result = recognition.get("ai_status", ai_status_result)
        document_tree = build_document_tree(recognition)
        render_tree = build_render_tree(document_tree, profile, anchor_mapping=template_bundle.anchor_mapping)

        if output_docx:
            render_mode = mode if source.suffix.lower() == ".docx" else "rebuild"
            render_report = render_word(
                render_tree,
                output_docx=styled_docx,
                mode=render_mode,
                input_docx=source if render_mode == "inplace" else None,
                template_bundle=template_bundle,
            )
            if render_report.get("failed_operations"):
                status = "completed_with_warnings"

        quality_report = QualityChecker().check(document_tree, render_tree, profile, recognition, render_report)
        if quality_report["blocking_issue_count"]:
            status = "completed_with_warnings"

        if save_intermediate:
            save_raw_document(raw_document, output_dir / "raw_document.json")
            save_recognition(recognition, output_dir / "recognize.json")
            save_document_tree(document_tree, output_dir / "tree.json")
            save_render_tree(render_tree, output_dir / "render.json")
            to_json_file(render_report, output_dir / "render_report.json")
            to_json_file({"version": "audit-log-v1", "entries": audit_log + raw_document.audit_log + document_tree.audit_log + render_tree.audit_log}, output_dir / "audit_log.json")
            write_quality_report(quality_report, output_dir / "quality_report.json", output_dir / "quality_report.html")

        if output_pdf:
            to_json_file({"status": "unsupported", "message": "PDF export backend is reserved."}, output_dir / "styled.pdf.json")

        if delivery and output_docx and styled_docx.exists():
            delivery_target = _copy_delivery(styled_docx, Path(delivery), source)
            delivery_copies.append(str(delivery_target))
    except AIRecognitionError as exc:
        status = "failed"
        ai_status_result = {"mode": recognition_mode, "status": "failed", "error": str(exc)}
        audit_log.append({"severity": "error", "code": "ai_recognition_failed", "message": str(exc)})
        to_json_file({"version": "audit-log-v1", "entries": audit_log}, output_dir / "audit_log.json")
    except Exception as exc:
        status = "failed"
        audit_log.append({"severity": "error", "code": "pipeline_failed", "message": str(exc)})
        to_json_file({"version": "audit-log-v1", "entries": audit_log}, output_dir / "audit_log.json")

    finished_at = datetime.now(timezone.utc).isoformat()
    artifacts = {
        "raw_document": str(output_dir / "raw_document.json"),
        "recognize": str(output_dir / "recognize.json"),
        "tree": str(output_dir / "tree.json"),
        "render": str(output_dir / "render.json"),
        "render_report": str(output_dir / "render_report.json"),
        "quality_report": str(output_dir / "quality_report.json"),
        "audit_log": str(output_dir / "audit_log.json"),
        "styled_docx": str(styled_docx) if output_docx else None,
    }
    result = {
        "version": "document-engine-result-v1",
        "status": status,
        "input": str(source),
        "output_dir": str(output_dir),
        "run_dir": str(output_dir),
        "started_at": started_at,
        "finished_at": finished_at,
        "recognition_mode": recognition_mode,
        "ai_status": ai_status_result,
        "template_source": str(template_bundle.source_path) if template_bundle else str(template) if template else str(DEFAULT_TEMPLATE_PROFILE),
        "template_type": template_bundle.source_type if template_bundle else template_type,
        "template_docx": str(template_bundle.template_docx) if template_bundle and template_bundle.template_docx else None,
        "template_uid": template_bundle.template_uid if template_bundle else None,
        "template_repository": str(template_repository),
        "anchor_mapping_path": str(template_bundle.anchor_mapping_path) if template_bundle and template_bundle.anchor_mapping_path else None,
        "validation_report_path": str(template_bundle.validation_report_path) if template_bundle and template_bundle.validation_report_path else None,
        "delivery_copies": delivery_copies,
        "artifacts": artifacts,
    }
    to_json_file(result, output_dir / "run_result.json")
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Document Engine CLI")
    subparsers = parser.add_subparsers(dest="command")
    build_template = subparsers.add_parser("build-template", help="Build and cache template style anchors.")
    build_template.add_argument("--template", required=True)
    build_template.add_argument("--repository", default="template_repository")
    build_template.add_argument("--required-semantic-ids", default=",".join(DEFAULT_REQUIRED_SEMANTIC_IDS))
    build_template.add_argument("--force", action="store_true")

    process = subparsers.add_parser("process", help="Process one document or a batch folder.")
    process.add_argument("--input", required=True)
    process.add_argument("--template")
    process.add_argument("--template-type", choices=["auto", "docx-bundle", "json-profile", "template-uid"], default="auto")
    process.add_argument("--template-repository", default="template_repository")
    process.add_argument("--output", default="output")
    process.add_argument("--delivery")
    process.add_argument("--mode", choices=["inplace", "rebuild"], default="inplace")
    process.add_argument("--recognition-mode", choices=["rules", "ai_rules"], default="rules")
    process.add_argument("--output-docx", action="store_true", default=True)
    process.add_argument("--output-pdf", action="store_true")
    process.add_argument("--save-intermediate", action="store_true", default=True)
    process.add_argument("--enable-review", action="store_true")
    process.add_argument("--batch", action="store_true")
    process.add_argument("--debug", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "build-template":
        required = _split_csv(args.required_semantic_ids)
        result = build_template_anchors(args.template, repository_root=args.repository, required_semantic_ids=required, force=args.force)
        print(
            {
                "success": result["success"],
                "cached": result["cached"],
                "template_uid": result["template_uid"],
                "mapping_path": result["mapping_path"],
                "validation_report_path": result["validation_report_path"],
            }
        )
        return 0 if result["success"] else 1

    if args.command != "process":
        parser.print_help()
        return 2
    if args.batch:
        from document_engine.batch.processor import process_batch

        summary = process_batch(
            args.input,
            args.template,
            args.output,
            mode=args.mode,
            template_type=args.template_type,
            recognition_mode=args.recognition_mode,
            template_repository=args.template_repository,
        )
        return 1 if summary["failed"] else 0
    result = process_one(
        args.input,
        args.template,
        args.output,
        mode=args.mode,
        template_type=args.template_type,
        recognition_mode=args.recognition_mode,
        output_docx=args.output_docx,
        output_pdf=args.output_pdf,
        save_intermediate=args.save_intermediate,
        enable_review=args.enable_review,
        debug=args.debug,
        delivery=args.delivery,
        template_repository=args.template_repository,
    )
    return 0 if result["status"] != "failed" else 1


def _copy_delivery(styled_docx: Path, delivery: Path, source: Path) -> Path:
    if delivery.suffix.lower() == ".docx":
        target = delivery
    else:
        target = delivery / f"{source.stem}_styled.docx"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(styled_docx, target)
    return target


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in str(value or "").replace("，", ",").split(",") if item.strip()]


if __name__ == "__main__":
    raise SystemExit(main())
