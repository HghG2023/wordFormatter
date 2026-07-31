from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable

from document_engine.recognition.providers.base import StructureDecisionProvider
from document_engine.recognition.providers.rule_only import RuleOnlyDecisionProvider
from document_engine.utils.json_io import from_json_file

from .anchor_detector import AnchorDetector, normalize_semantic_id
from .anchor_mapping import StyleAnchorMapping
from .repository import TemplateRepository, compute_sha256
from .scanner import DocxLightScanner
from .validator import AnchorValidator
from .semantic_detector import detect_semantic_content_anchors


ANCHOR_DETECTION_VERSION = "semantic-content-v4"


DEFAULT_REQUIRED_SEMANTIC_IDS = [
    "document_title",
    *[f"heading.{level}" for level in range(1, 7)],
    "paragraph.body",
    "figure.container",
    "caption.figure",
    "caption.table",
    "table.default",
]


class TemplateAnchorBuilder:
    def __init__(
        self,
        repository: TemplateRepository | None = None,
        scanner: DocxLightScanner | None = None,
        detector: AnchorDetector | None = None,
        validator: AnchorValidator | None = None,
        decision_provider: StructureDecisionProvider | None = None,
    ):
        self.repository = repository or TemplateRepository()
        self.scanner = scanner or DocxLightScanner()
        self.detector = detector or AnchorDetector()
        self.validator = validator or AnchorValidator()
        self.decision_provider = decision_provider or RuleOnlyDecisionProvider()

    def build(
        self,
        template_path: str | Path,
        required_semantic_ids: Iterable[str] | None = None,
        candidate_semantic_ids: Iterable[str] | None = None,
        anchor_hints: Dict[str, Any] | None = None,
        force: bool = False,
    ) -> Dict[str, Any]:
        required = _unique_semantic_ids(required_semantic_ids or [])
        candidates = _unique_semantic_ids(candidate_semantic_ids or DEFAULT_REQUIRED_SEMANTIC_IDS)
        candidates = _unique_semantic_ids([*candidates, *required])
        source_sha256 = compute_sha256(template_path)
        provider_type, provider_model = _provider_identity(self.decision_provider)
        detector_contract = ":".join(
            [
                ANCHOR_DETECTION_VERSION,
                self.scanner.sampling_contract,
                provider_type,
                provider_model,
                ",".join(sorted(candidates)),
            ]
        )
        template_uid = self.repository.template_uid(source_sha256, required, detector_contract)
        if not force and self.repository.has_mapping(template_uid):
            mapping = self.repository.load_mapping(template_uid)
            validation_report = from_json_file(self.repository.validation_report_path(template_uid))
            return {
                "success": bool(validation_report.get("valid")),
                "cached": True,
                "template_uid": template_uid,
                "mapping": mapping,
                "mapping_path": str(self.repository.mapping_path(template_uid)),
                "validation_report_path": str(self.repository.validation_report_path(template_uid)),
                "scan_summary_path": str(self.repository.scan_summary_path(template_uid)),
                "source_docx": str(self.repository.source_docx_path(template_uid)),
                "validation_report": validation_report,
                "provider": {"provider_type": provider_type, "model": provider_model},
            }
        scan = self.scanner.scan(template_path)
        semantic_anchors = detect_semantic_content_anchors(scan, candidates, self.decision_provider)
        anchors = self.detector.detect(scan, candidates, anchor_hints, semantic_anchors)
        mapping = StyleAnchorMapping(
            template_uid=template_uid,
            source_filename=Path(template_path).name,
            source_sha256=source_sha256,
            required_semantic_ids=required,
            anchors=anchors,
            mapping_version="3.0",
            created_at=datetime.now(timezone.utc).isoformat(),
            detection={
                "contract": detector_contract,
                "strategy": "content_semantics_then_frequency_then_style_definition",
                "provider_type": provider_type,
                "model": provider_model,
                "candidate_semantic_ids": candidates,
                "sampling": scan.sampling,
            },
        )
        validation_report = self.validator.validate(mapping, scan)
        paths = self.repository.save_package(template_path, mapping, validation_report, scan.to_dict())
        return {
            "success": bool(validation_report.get("valid")),
            "cached": False,
            "template_uid": template_uid,
            "mapping": mapping,
            "validation_report": validation_report,
            "mapping_path": str(paths["mapping"]),
            "validation_report_path": str(paths["validation_report"]),
            "scan_summary_path": str(paths["scan_summary"]),
            "source_docx": str(paths["source_docx"]),
            "provider": {"provider_type": provider_type, "model": provider_model},
            "sampling": scan.sampling,
        }


def build_template_anchors(
    template_path: str | Path,
    repository_root: str | Path = "template_repository",
    required_semantic_ids: Iterable[str] | None = None,
    candidate_semantic_ids: Iterable[str] | None = None,
    anchor_hints: Dict[str, Any] | None = None,
    force: bool = False,
    decision_provider: StructureDecisionProvider | None = None,
    full_scan_paragraph_limit: int = 400,
    max_sampled_paragraphs: int = 240,
    max_sampled_tables: int = 40,
) -> Dict[str, Any]:
    scanner = DocxLightScanner(
        full_scan_paragraph_limit=full_scan_paragraph_limit,
        max_sampled_paragraphs=max_sampled_paragraphs,
        max_sampled_tables=max_sampled_tables,
    )
    return TemplateAnchorBuilder(
        TemplateRepository(repository_root),
        scanner=scanner,
        decision_provider=decision_provider,
    ).build(
        template_path,
        required_semantic_ids=required_semantic_ids,
        candidate_semantic_ids=candidate_semantic_ids,
        anchor_hints=anchor_hints,
        force=force,
    )


def _provider_identity(provider: StructureDecisionProvider) -> tuple[str, str]:
    primary = getattr(provider, "primary", None)
    if primary is not None:
        primary_type = str(getattr(primary, "provider_type", type(primary).__name__))
        primary_model = str(getattr(primary, "model", ""))
        return f"{getattr(provider, 'provider_type', 'composite')}:{primary_type}", primary_model
    return str(getattr(provider, "provider_type", type(provider).__name__)), str(getattr(provider, "model", ""))


def _unique_semantic_ids(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(normalize_semantic_id(item) for item in values))
