from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable

from .anchor_detector import AnchorDetector, normalize_semantic_id
from .anchor_mapping import StyleAnchorMapping
from .repository import TemplateRepository, compute_sha256
from .scanner import DocxLightScanner
from .validator import AnchorValidator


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
    ):
        self.repository = repository or TemplateRepository()
        self.scanner = scanner or DocxLightScanner()
        self.detector = detector or AnchorDetector()
        self.validator = validator or AnchorValidator()

    def build(
        self,
        template_path: str | Path,
        required_semantic_ids: Iterable[str] | None = None,
        anchor_hints: Dict[str, Any] | None = None,
        force: bool = False,
    ) -> Dict[str, Any]:
        required = [normalize_semantic_id(item) for item in (required_semantic_ids or DEFAULT_REQUIRED_SEMANTIC_IDS)]
        source_sha256 = compute_sha256(template_path)
        template_uid = self.repository.template_uid(source_sha256, required)
        if not force and self.repository.has_mapping(template_uid):
            mapping = self.repository.load_mapping(template_uid)
            return {
                "success": True,
                "cached": True,
                "template_uid": template_uid,
                "mapping": mapping,
                "mapping_path": str(self.repository.mapping_path(template_uid)),
                "validation_report_path": str(self.repository.validation_report_path(template_uid)),
                "scan_summary_path": str(self.repository.scan_summary_path(template_uid)),
                "source_docx": str(self.repository.source_docx_path(template_uid)),
            }
        scan = self.scanner.scan(template_path)
        anchors = self.detector.detect(scan, required, anchor_hints)
        mapping = StyleAnchorMapping(
            template_uid=template_uid,
            source_filename=Path(template_path).name,
            source_sha256=source_sha256,
            required_semantic_ids=required,
            anchors=anchors,
            mapping_version="2.0",
            created_at=datetime.now(timezone.utc).isoformat(),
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
        }


def build_template_anchors(
    template_path: str | Path,
    repository_root: str | Path = "template_repository",
    required_semantic_ids: Iterable[str] | None = None,
    anchor_hints: Dict[str, Any] | None = None,
    force: bool = False,
) -> Dict[str, Any]:
    return TemplateAnchorBuilder(TemplateRepository(repository_root)).build(
        template_path,
        required_semantic_ids=required_semantic_ids,
        anchor_hints=anchor_hints,
        force=force,
    )
