from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Dict

from document_engine.refinement.contracts import RefinementPlan

from .base import FinalizerResult
from .libreoffice import LibreOfficeFinalizer
from .update_on_open import UpdateOnOpenFinalizer
from .word_com import WordComFinalizer


def finalize_fields(docx_path: str | Path, config: Dict[str, Any], plan: RefinementPlan) -> Dict[str, Any]:
    requested = str(config.get("backend", "auto"))
    fallback = str(config.get("fallback", "update_on_open"))
    require_fresh = bool(config.get("require_fresh_results", False))
    timeout = int(config.get("timeout_seconds", 120))
    export_pdf = bool(config.get("export_pdf", False))
    selected = _select(requested, fallback, require_fresh)
    if selected == "none":
        result = FinalizerResult("none", "skipped", "skipped", True, capabilities={"refreshes_fields": False})
    else:
        backend = {
            "word_com": WordComFinalizer,
            "libreoffice": LibreOfficeFinalizer,
            "update_on_open": UpdateOnOpenFinalizer,
        }[selected]()
        result = backend.finalize(docx_path, timeout_seconds=timeout, export_pdf=export_pdf)
        if result.status == "failed" and selected != fallback and fallback in {"word_com", "libreoffice", "update_on_open", "none"}:
            initial = result.to_dict()
            selected = fallback
            if fallback == "none":
                result = FinalizerResult("none", "skipped", "skipped", True, capabilities={"refreshes_fields": False})
            else:
                fallback_backend = {
                    "word_com": WordComFinalizer,
                    "libreoffice": LibreOfficeFinalizer,
                    "update_on_open": UpdateOnOpenFinalizer,
                }[fallback]()
                result = fallback_backend.finalize(docx_path, timeout_seconds=timeout, export_pdf=export_pdf)
            result.warnings.insert(0, {
                "code": "field_backend_fallback",
                "message": f"Backend {initial['backend']} failed; fallback {fallback} was used.",
                "initial_error": initial.get("error"),
            })
    payload = result.to_dict()
    payload.update({
        "schema_version": "field-update-report-v1",
        "requested_backend": requested,
        "selected_backend": selected,
        "fallback": fallback,
        "require_fresh_results": require_fresh,
        "source_sha256": plan.source_sha256,
        "tree_hash": plan.tree_hash,
        "template_hash": plan.template_hash,
        "config_hash": plan.config_hash,
        "tool_version": plan.tool_version,
        "rule_version": plan.rule_version,
        "template_version": plan.template_version,
        "execution_environment": plan.execution_environment,
    })
    if require_fresh and payload["freshness"] != "fresh":
        payload["status"] = "failed"
        payload["error"] = payload.get("error") or {"code": "FRESH_FIELDS_REQUIRED", "message": "No available backend guaranteed fresh field results."}
    return payload


def _select(requested: str, fallback: str, require_fresh: bool) -> str:
    if requested != "auto":
        return requested
    word_available, _ = WordComFinalizer().available()
    if word_available:
        return "word_com"
    libreoffice_available, _ = LibreOfficeFinalizer().available()
    if libreoffice_available:
        return "libreoffice"
    if require_fresh:
        return fallback
    return fallback if fallback in {"update_on_open", "none"} else "update_on_open"
