from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Any, Dict

from docx import Document

from document_engine.input.package_inventory import sha256_file
from document_engine.raw.schema import RawDocument
from document_engine.render_tree.schema import RenderTree
from document_engine.render_tree.validator import validate_render_tree
from document_engine.template.profile import TemplateBundle
from document_engine.utils.errors import DocumentEngineError

from .operation_executor import execute_operation
from .post_render_validator import validate_post_render
from .source_locator import SourceLocator
from .style_importer import import_template_style_dependencies
from .template_package_importer import import_template_package_authority


class DocxInPlaceCompiler:
    """Formal first-delivery renderer: copy, bind, mutate in place, and verify."""

    def compile(
        self,
        render_tree: RenderTree,
        raw_document: RawDocument,
        input_docx: str | Path,
        output_docx: str | Path,
        *,
        template_bundle: TemplateBundle,
        style_bindings: Dict[str, Any],
        style_conflict_policy: str = "replace-template-owned",
    ) -> Dict[str, Any]:
        started = time.perf_counter()
        source = Path(input_docx).resolve()
        target = Path(output_docx).resolve()
        if sha256_file(source) != raw_document.source_sha256:
            raise DocumentEngineError(
                "Input DOCX hash no longer matches the prepared RawDocument.",
                code="INPUT_DOCX_INVALID",
                category="input",
            )
        render_issues = validate_render_tree(render_tree)
        if render_issues:
            raise DocumentEngineError(
                "RenderTree failed validation before compilation.",
                code="RENDER_OPERATION_FAILED",
                category="render",
                details={"issues": render_issues},
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        style_import = import_template_style_dependencies(
            target,
            template_bundle.template_docx,
            style_bindings,
            conflict_policy=style_conflict_policy,
        )
        if style_import["status"] == "blocked":
            return _report("blocked", target, [], style_import, {}, started)
        document = Document(str(target))
        locator = SourceLocator(document)
        results = []
        for node_id in _preorder(render_tree, render_tree.root_id):
            for operation in render_tree.nodes[node_id].operations:
                results.append(execute_operation(operation.to_dict(), locator).to_dict())
        temporary = target.with_name(f".{target.name}.writing.docx")
        template_package: Dict[str, Any] = {"status": "not_run"}
        try:
            document.save(str(temporary))
            template_package = import_template_package_authority(temporary, template_bundle.template_docx)
            if template_package["status"] == "blocked":
                return _report("blocked", target, results, style_import, {}, started, template_package)
            os.replace(temporary, target)
        finally:
            if temporary.exists():
                temporary.unlink()
        integrity = validate_post_render(source, target)
        critical_failures = [item for item in results if item["status"] in {"failed", "blocked"}]
        review_items = [item for item in results if item["status"] in {"review_required", "unsupported"}]
        status = "blocked" if critical_failures or integrity.get("status") != "passed" else ("review_required" if review_items else "passed")
        return _report(status, target, results, style_import, integrity, started, template_package)


def _preorder(render_tree: RenderTree, node_id: str):
    yield node_id
    for child_id in render_tree.nodes[node_id].children:
        yield from _preorder(render_tree, child_id)


def _report(
    status: str,
    target: Path,
    operations: list[Dict[str, Any]],
    style_import: Dict[str, Any],
    integrity: Dict[str, Any],
    started: float,
    template_package: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    return {
        "schema_version": "render-report-v2",
        "mode": "inplace",
        "status": status,
        "output_docx": str(target),
        "style_import": style_import,
        "template_package_import": template_package or {"status": "not_run"},
        "operations": operations,
        "success_operations": sum(1 for item in operations if item["status"] == "success"),
        "failed_operations": sum(1 for item in operations if item["status"] in {"failed", "blocked"}),
        "review_operations": sum(1 for item in operations if item["status"] in {"review_required", "unsupported"}),
        "content_integrity": integrity,
        "duration_ms": round((time.perf_counter() - started) * 1000, 3),
    }
