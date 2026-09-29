from __future__ import annotations

import argparse
import json
import os
import shutil
import yaml
import ipaddress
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
from document_engine.template_style.builder import build_template_anchors
from document_engine.tree.builder import build_document_tree
from document_engine.tree.serializer import save_document_tree
from document_engine.utils.file_utils import ensure_dir, timestamped_run_dir
from document_engine.utils.json_io import from_json_file, to_json_file
from document_engine.contracts.job_manifest import EngineConfig
from document_engine.input.package_inventory import inspect_docx_package
from document_engine.template.style_catalog import build_style_catalog
from document_engine.template.validator import validate_template_coverage
from document_engine.workflow.compile import compile_workspace
from document_engine.workflow.prepare import prepare_document
from document_engine.workflow.process import process_document
from document_engine.recognition.providers.openai_compatible_provider import (
    ALLOWED_PROVIDER_CONFIG_KEYS,
    OpenAICompatibleProvider,
    normalize_provider_type,
)
from document_engine.recognition.providers.rule_only import RuleOnlyDecisionProvider
from document_engine.refinement.config import RefinementConfig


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
    """Deprecated compatibility API; the CLI uses document_engine.workflow."""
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
    parser = argparse.ArgumentParser(description="Enterprise DOCX semantic compiler")
    subparsers = parser.add_subparsers(dest="command", required=True)
    build_template = subparsers.add_parser("build-template", help="Build and cache template style anchors.")
    build_template.add_argument("--template", required=True)
    build_template.add_argument("--repository", default="template_repository")
    build_template.add_argument(
        "--required-semantic-ids",
        default="",
        help="Optional roles that must exist; omitted roles are candidates only and do not block template registration.",
    )
    build_template.add_argument("--force", action="store_true")
    build_template.add_argument("--provider", choices=["rule-only", "openai", "dashscope", "deepseek", "openai-compatible"], default="rule-only")
    build_template.add_argument("--provider-config", help="UTF-8 JSON containing non-secret provider settings.")
    build_template.add_argument("--full-scan-paragraph-limit", type=int, default=400)
    build_template.add_argument("--max-sampled-paragraphs", type=int, default=240)
    build_template.add_argument("--max-sampled-tables", type=int, default=40)

    process = subparsers.add_parser("process", help="Run prepare, semantic decision, compile, and quality gates.")
    _add_common_process_arguments(process)

    prepare = subparsers.add_parser("prepare", help="Create a replayable external decision workspace.")
    _add_common_process_arguments(prepare)

    compile_command = subparsers.add_parser("compile", help="Compile a prepared workspace with an external decision response.")
    compile_command.add_argument("--workspace", required=True)
    compile_command.add_argument("--decision-response", required=True)

    validate_template = subparsers.add_parser("validate-template", help="Validate a template profile and concrete DOCX styles.")
    validate_template.add_argument("--template", required=True)
    validate_template.add_argument("--template-type", choices=["auto", "docx-template", "docx-bundle", "json-profile", "template-uid"], default="auto")
    validate_template.add_argument("--template-repository", default="template_repository")
    validate_template.add_argument("--input-docx", help="Required for a JSON profile to validate styles against a target DOCX.")
    validate_template.add_argument(
        "--refinement-profile",
        help="Optional UTF-8 YAML/JSON profile used to prove fallback coverage for non-core styles.",
    )

    inspect_docx = subparsers.add_parser("inspect-docx", help="Validate and inventory a DOCX package without modifying it.")
    inspect_docx.add_argument("--input", required=True)
    inspect_docx.add_argument("--output")

    capability = subparsers.add_parser("capability", help="List or describe isolated formatting capabilities.")
    capability_sub = capability.add_subparsers(dest="capability_command", required=True)
    capability_sub.add_parser("list")
    capability_describe = capability_sub.add_parser("describe")
    capability_describe.add_argument("capability_id")

    web = subparsers.add_parser("web", help="Start the local-only Web workbench.")
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8765)
    web.add_argument("--state-root", default=str(Path(os.getenv("LOCALAPPDATA", Path.home())) / "WordFormatter"))
    web.add_argument("--open-browser", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "capability":
        from document_engine.application.capabilities import CAPABILITY_MANIFESTS, list_capabilities

        if args.capability_command == "list":
            print(json.dumps(list_capabilities(), ensure_ascii=False, indent=2))
            return 0
        manifest = CAPABILITY_MANIFESTS.get(args.capability_id)
        if manifest is None:
            parser.error(f"unknown capability: {args.capability_id}")
        print(json.dumps(manifest.to_dict(), ensure_ascii=False, indent=2))
        return 0
    if args.command == "web":
        try:
            address = ipaddress.ip_address(args.host)
        except ValueError:
            if args.host != "localhost":
                parser.error("--host must be a loopback address; remote binding requires an authentication module")
        else:
            if not address.is_loopback:
                parser.error("--host must be loopback; remote binding requires an authentication module")
        try:
            import uvicorn
            from document_engine.webapp import create_app
        except ImportError as exc:
            parser.error(f"Web dependencies are missing: {exc}. Install with pip install -e .[web]")
        if args.open_browser:
            import threading
            import webbrowser

            threading.Timer(0.8, lambda: webbrowser.open(f"http://{args.host}:{args.port}")).start()
        uvicorn.run(create_app(args.state_root), host=args.host, port=args.port)
        return 0
    if args.command == "build-template":
        required = _split_csv(args.required_semantic_ids)
        normalized_provider = normalize_provider_type(args.provider)
        decision_provider = (
            RuleOnlyDecisionProvider()
            if normalized_provider == "rule-only"
            else OpenAICompatibleProvider.from_config(normalized_provider, _load_provider_config(args.provider_config))
        )
        result = build_template_anchors(
            args.template,
            repository_root=args.repository,
            required_semantic_ids=required,
            force=args.force,
            decision_provider=decision_provider,
            full_scan_paragraph_limit=args.full_scan_paragraph_limit,
            max_sampled_paragraphs=args.max_sampled_paragraphs,
            max_sampled_tables=args.max_sampled_tables,
        )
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

    if args.command == "inspect-docx":
        inventory = inspect_docx_package(args.input)
        if args.output:
            to_json_file(inventory, args.output)
        print(json.dumps(inventory, ensure_ascii=False, indent=2))
        return 0
    if args.command == "validate-template":
        bundle = load_template_bundle(args.template, template_type=args.template_type, template_repository=args.template_repository)
        catalog_source = bundle.template_docx or (Path(args.input_docx) if args.input_docx else None)
        if catalog_source is None:
            parser.error("validate-template with a JSON profile requires --input-docx")
        catalog = build_style_catalog(catalog_source, template_uid=bundle.template_uid)
        refinement = None
        if args.refinement_profile:
            try:
                refinement = RefinementConfig.load(args.refinement_profile, strict=True)
            except Exception as exc:
                issue = {
                    "severity": "error",
                    "code": "invalid_refinement_profile",
                    "message": str(exc),
                    "path": str(Path(args.refinement_profile).resolve()),
                }
                result = validate_template_coverage(
                    bundle.profile,
                    catalog,
                    anchor_mapping=bundle.anchor_mapping,
                )
                result["status"] = "blocked"
                result["valid"] = False
                result["optional_issues"].append(issue)
                result["profile_issues"].append(issue)
                result["refinement_coverage"].update({
                    "provided": True,
                    "enabled": False,
                    "style_fallbacks_enabled": False,
                })
                result["refinement_profile"] = str(Path(args.refinement_profile).resolve())
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return 4
        result = validate_template_coverage(
            bundle.profile,
            catalog,
            anchor_mapping=bundle.anchor_mapping,
            refinement=refinement,
        )
        result["refinement_profile"] = str(Path(args.refinement_profile).resolve()) if args.refinement_profile else None
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return _exit_code(result.get("status"))
    if args.command == "compile":
        result = compile_workspace(args.workspace, decision_response_path=args.decision_response)
        _print_result(result, machine=True)
        return _exit_code(result.get("status"))
    if args.command in {"prepare", "process"}:
        config = _config_from_args(args)
        if args.command == "prepare":
            try:
                result = prepare_document(
                    args.input,
                    args.template,
                    args.output,
                    config=config,
                    template_type=args.template_type,
                    template_repository=args.template_repository,
                )
            except Exception:
                terminal_result = Path(args.output) / "run_result.json"
                if not terminal_result.exists():
                    raise
                result = from_json_file(terminal_result)
        else:
            provider_config = _load_provider_config(args.provider_config)
            result = process_document(
                args.input,
                args.template,
                args.output,
                config=config,
                template_type=args.template_type,
                template_repository=args.template_repository,
                provider_config=provider_config,
                decision_response_path=args.decision_response,
            )
        if args.review_report:
            source_value = str(result.get("artifacts", {}).get("review_report_html") or "").strip()
            source_report = Path(source_value) if source_value else None
            if source_report is not None and source_report.is_file():
                target_report = Path(args.review_report)
                target_report.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_report, target_report)
        _print_result(result, machine=bool(args.json))
        return _exit_code(result.get("status"))
    parser.print_help()
    return 2


def _add_common_process_arguments(command: argparse.ArgumentParser) -> None:
    command.add_argument("--input", required=True, help="Source DOCX path.")
    command.add_argument("--template", help="Formatted DOCX, template bundle, JSON profile, or template uid.")
    command.add_argument("--template-type", choices=["auto", "docx-template", "docx-bundle", "json-profile", "template-uid"], default="auto")
    command.add_argument("--template-repository", default="template_repository")
    command.add_argument("--output", required=True, help="Workspace path for prepare, output root for process.")
    command.add_argument("--recognition-mode", choices=["hybrid-strict", "hybrid-permissive", "rules-only", "external-file"])
    command.add_argument(
        "--provider",
        choices=["rule-only", "openai", "dashscope", "deepseek", "openai-compatible", "external-file"],
        help="Provider alias. Selecting an AI provider implies hybrid-permissive unless recognition mode is explicit.",
    )
    command.add_argument("--provider-config", help="UTF-8 JSON containing non-secret provider settings.")
    command.add_argument("--decision-response", help="External decision response for external-file mode.")
    command.add_argument("--strict", action="store_true", help="Block ambiguous provider/template behavior.")
    command.add_argument("--preserve-text", action="store_true", default=True, help="Preserve visible source text (required in this delivery).")
    command.add_argument("--direct-formatting-policy", choices=["none", "safe", "aggressive"], default="safe")
    command.add_argument(
        "--style-conflict-policy",
        choices=["replace-template-owned", "block"],
        default="replace-template-owned",
        help="Resolve template-owned style ID conflicts by stable replacement (default) or block for audit.",
    )
    command.add_argument("--caption-binding-threshold", type=float, default=0.72)
    command.add_argument("--review-threshold", type=float, default=0.70)
    command.add_argument("--log-level", choices=["DEBUG", "INFO", "WARNING", "ERROR"], default="INFO")
    command.add_argument("--refinement-enabled", action=argparse.BooleanOptionalAction, default=None)
    command.add_argument("--refinement-profile", help="UTF-8 YAML/JSON refinement profile.")
    command.add_argument("--refinement-mode", choices=["apply", "dry-run", "audit-only"], default=None)
    command.add_argument("--micro-typography", action=argparse.BooleanOptionalAction, default=None, help="Enable context/language-aware character-level refinement.")
    command.add_argument("--micro-typography-profile", help="UTF-8 YAML/JSON phase-2 profile or refinement profile.")
    command.add_argument("--cleanup-whitespace", action=argparse.BooleanOptionalAction, default=None, help="Enable conservative exact-span whitespace and redundant-tab cleanup.")
    command.add_argument("--cleanup-blank-paragraphs", action=argparse.BooleanOptionalAction, default=None, help="Enable deletion only for proven-safe redundant blank paragraphs.")
    command.add_argument("--safety-level", choices=["conservative", "standard", "strict"], default=None)
    command.add_argument("--render-validation", choices=["auto", "word", "libreoffice", "none"], default=None)
    command.add_argument("--emit-language-report", action=argparse.BooleanOptionalAction, default=None)
    command.add_argument("--emit-cleanup-report", action=argparse.BooleanOptionalAction, default=None)
    command.add_argument("--field-update-backend", choices=["auto", "word-com", "libreoffice", "update-on-open", "none"], default=None)
    command.add_argument("--require-fresh-fields", action=argparse.BooleanOptionalAction, default=None)
    command.add_argument("--render-pdf", action=argparse.BooleanOptionalAction, default=None)
    command.add_argument("--review-report", help="Optional copy destination for the local HTML review report.")
    command.add_argument("--json", action="store_true", help="Emit the full machine-readable result JSON.")


def _config_from_args(args: argparse.Namespace) -> EngineConfig:
    provider_type = normalize_provider_type(args.provider or os.getenv("WORDFORMATTER_AI_PROVIDER", ""))
    recognition_mode = args.recognition_mode
    if recognition_mode is None:
        if provider_type in {"openai", "dashscope", "deepseek", "openai-compatible"}:
            recognition_mode = "hybrid-permissive"
        elif provider_type == "external-file":
            recognition_mode = "external-file"
        else:
            recognition_mode = "rules-only"
    strictness = "strict" if args.strict or recognition_mode == "hybrid-strict" else "permissive"
    if recognition_mode == "rules-only":
        provider_type = "rule-only"
    elif recognition_mode == "external-file":
        provider_type = "external-file"
    elif not provider_type:
        provider_type = "openai"
    refinement_payload: Dict[str, Any] = {}
    if args.refinement_profile:
        refinement_payload = RefinementConfig.load(args.refinement_profile, strict=True if args.strict else None).to_dict()
    if args.micro_typography_profile:
        profile_payload = yaml.safe_load(Path(args.micro_typography_profile).read_text(encoding="utf-8")) or {}
        if not isinstance(profile_payload, dict):
            raise ValueError("Micro-typography profile must contain an object")
        micro_payload = profile_payload.get("micro_typography", profile_payload)
        if not isinstance(micro_payload, dict):
            raise ValueError("micro_typography profile section must contain an object")
        refinement_payload["micro_typography"] = micro_payload
        refinement_payload["enabled"] = True
    if args.refinement_enabled is not None:
        refinement_payload["enabled"] = bool(args.refinement_enabled)
    elif args.refinement_profile:
        refinement_payload["enabled"] = True
    if args.refinement_mode:
        refinement_payload["mode"] = str(args.refinement_mode).replace("-", "_")
    micro_requested = any(value is not None for value in (
        args.micro_typography, args.cleanup_whitespace, args.cleanup_blank_paragraphs,
        args.safety_level, args.render_validation, args.emit_language_report, args.emit_cleanup_report,
    )) or bool(args.micro_typography_profile)
    if micro_requested:
        refinement_payload["enabled"] = True
        micro = refinement_payload.setdefault("micro_typography", {})
        if args.micro_typography is not None:
            micro["enabled"] = bool(args.micro_typography)
        elif any(value is True for value in (args.cleanup_whitespace, args.cleanup_blank_paragraphs)) or args.micro_typography_profile:
            micro["enabled"] = True
        if args.cleanup_whitespace is not None:
            micro.setdefault("cleanup", {}).setdefault("spaces", {})["enabled"] = bool(args.cleanup_whitespace)
            micro.setdefault("cleanup", {}).setdefault("tabs", {})["enabled"] = bool(args.cleanup_whitespace)
        if args.cleanup_blank_paragraphs is not None:
            micro.setdefault("cleanup", {}).setdefault("blank_paragraphs", {})["enabled"] = bool(args.cleanup_blank_paragraphs)
        if args.safety_level:
            micro["safety_level"] = args.safety_level
        if args.render_validation:
            micro["render_validation"] = args.render_validation
        if args.emit_language_report is not None:
            micro["emit_language_report"] = bool(args.emit_language_report)
        if args.emit_cleanup_report is not None:
            micro["emit_cleanup_report"] = bool(args.emit_cleanup_report)
    if args.field_update_backend:
        refinement_payload.setdefault("field_update", {})["backend"] = str(args.field_update_backend).replace("-", "_")
    if args.require_fresh_fields is not None:
        refinement_payload.setdefault("field_update", {})["require_fresh_results"] = bool(args.require_fresh_fields)
    if args.render_pdf is not None:
        refinement_payload.setdefault("field_update", {})["export_pdf"] = bool(args.render_pdf)
        refinement_payload.setdefault("quality", {})["render_pdf"] = bool(args.render_pdf)
    return EngineConfig(
        recognition_mode=recognition_mode,
        provider_type=provider_type,
        strictness=strictness,
        preserve_text=bool(args.preserve_text),
        rewrite_numbering=False,
        direct_formatting_policy=args.direct_formatting_policy,
        style_conflict_policy=args.style_conflict_policy,
        caption_binding_threshold=args.caption_binding_threshold,
        review_threshold=args.review_threshold,
        refinement=refinement_payload,
    )


def _load_provider_config(path: str | None) -> Dict[str, Any]:
    if not path:
        return {}
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Provider config must be a JSON object.")
    forbidden = [
        key
        for key in payload
        if key != "api_key_env" and any(token in key.lower() for token in ("api_key", "token", "secret", "password"))
    ]
    if forbidden:
        raise ValueError(f"Provider config must not contain secrets: {forbidden}")
    unknown = sorted(set(payload) - ALLOWED_PROVIDER_CONFIG_KEYS)
    if unknown:
        raise ValueError(f"Provider config contains unsupported settings: {unknown}")
    return payload


def _exit_code(status: str | None) -> int:
    return {"passed": 0, "prepared": 0, "review_required": 3, "blocked": 4, "failed": 1}.get(str(status), 1)


def _print_result(result: Dict[str, Any], *, machine: bool) -> None:
    if machine:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    print(f"status: {result.get('status', 'unknown')}")
    if result.get("output_docx"):
        print(f"output: {result['output_docx']}")
    print(f"reviews: {result.get('required_review_count', 0)}")
    if result.get("error"):
        print(f"error: {result['error'].get('code', 'ERROR')} - {result['error'].get('message', '')}")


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
