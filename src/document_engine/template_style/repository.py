from __future__ import annotations

import hashlib
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable

from document_engine.utils.json_io import from_json_file, to_json_file

from .anchor_mapping import StyleAnchorMapping


def compute_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def contract_hash(required_semantic_ids: Iterable[str], detector_contract: str = "") -> str:
    payload = "\n".join([detector_contract, *sorted(str(item) for item in required_semantic_ids)])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:8]


class TemplateRepository:
    def __init__(self, root: str | Path = "template_repository"):
        self.root = Path(root)
        self.packages_dir = self.root / "packages"
        self.index_path = self.root / "index.json"

    def template_uid(self, source_sha256: str, required_semantic_ids: Iterable[str], detector_contract: str = "") -> str:
        return f"tpl_{source_sha256[:8]}_contract_{contract_hash(required_semantic_ids, detector_contract)}"

    def package_dir(self, template_uid: str) -> Path:
        return self.packages_dir / template_uid

    def mapping_path(self, template_uid: str) -> Path:
        return self.package_dir(template_uid) / "style_anchor_mapping.json"

    def validation_report_path(self, template_uid: str) -> Path:
        return self.package_dir(template_uid) / "validation_report.json"

    def scan_summary_path(self, template_uid: str) -> Path:
        return self.package_dir(template_uid) / "scan_summary.json"

    def source_docx_path(self, template_uid: str) -> Path:
        return self.package_dir(template_uid) / "source.docx"

    def load_index(self) -> Dict[str, Any]:
        if not self.index_path.exists():
            return {"version": "template-repository-v1", "templates": []}
        return from_json_file(self.index_path)

    def save_index(self, index: Dict[str, Any]) -> Path:
        return to_json_file(index, self.index_path)

    def has_mapping(self, template_uid: str) -> bool:
        return self.mapping_path(template_uid).exists() and self.validation_report_path(template_uid).exists()

    def load_mapping(self, template_uid: str) -> StyleAnchorMapping:
        return StyleAnchorMapping.load(self.mapping_path(template_uid))

    def save_package(
        self,
        template_path: str | Path,
        mapping: StyleAnchorMapping,
        validation_report: Dict[str, Any],
        scan_summary: Dict[str, Any],
    ) -> Dict[str, Path]:
        package = self.package_dir(mapping.template_uid)
        package.mkdir(parents=True, exist_ok=True)
        shutil.copy2(template_path, self.source_docx_path(mapping.template_uid))
        mapping_path = mapping.save(self.mapping_path(mapping.template_uid))
        validation_path = to_json_file(validation_report, self.validation_report_path(mapping.template_uid))
        scan_path = to_json_file(scan_summary, self.scan_summary_path(mapping.template_uid))
        self._upsert_index(mapping, validation_report)
        return {
            "package_dir": package,
            "source_docx": self.source_docx_path(mapping.template_uid),
            "mapping": mapping_path,
            "validation_report": validation_path,
            "scan_summary": scan_path,
        }

    def _upsert_index(self, mapping: StyleAnchorMapping, validation_report: Dict[str, Any]) -> None:
        index = self.load_index()
        entry = {
            "template_uid": mapping.template_uid,
            "source_filename": mapping.source_filename,
            "source_sha256": mapping.source_sha256,
            "status": "valid" if validation_report.get("valid") else "invalid",
            "required_semantic_ids": list(mapping.required_semantic_ids),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        templates = [item for item in index.get("templates", []) if item.get("template_uid") != mapping.template_uid]
        templates.append(entry)
        index["templates"] = sorted(templates, key=lambda item: item["template_uid"])
        self.save_index(index)
