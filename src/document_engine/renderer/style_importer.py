from __future__ import annotations

import copy
import time
from pathlib import Path
from typing import Any, Dict, Iterable

from docx import Document
from lxml import etree


def import_template_style_dependencies(
    target_docx: str | Path,
    template_docx: str | Path | None,
    style_bindings: Dict[str, Any],
) -> Dict[str, Any]:
    """Import exact style dependency closure and referenced numbering definitions."""

    started = time.perf_counter()
    if template_docx is None:
        return _report("skipped", [], [], [], [], started, "No template DOCX; target styles were catalogued in place.")
    target_path = Path(target_docx)
    template_path = Path(template_docx)
    if not target_path.exists() or not template_path.exists():
        return _report("blocked", [], [], [], [], started, "Target or template DOCX does not exist.")
    requested = {str(item["style_id"]) for item in style_bindings.get("bindings", [])}
    source = Document(str(template_path))
    target = Document(str(target_path))
    source_styles = {_style_id(style): style for style in source.styles.element if etree.QName(style).localname == "style"}
    target_styles = {_style_id(style): style for style in target.styles.element if etree.QName(style).localname == "style"}
    missing = sorted(style_id for style_id in requested if style_id not in source_styles)
    closure, broken_dependencies = _dependency_closure(source_styles, requested)
    imported: list[str] = []
    reused: list[str] = []
    conflicts: list[Dict[str, Any]] = []
    cloned: Dict[str, Any] = {}
    for style_id in closure:
        source_style = source_styles[style_id]
        existing = target_styles.get(style_id)
        if existing is not None:
            if _canonical(existing) != _canonical(source_style):
                conflicts.append({"style_id": style_id, "code": "style_id_conflict"})
            else:
                reused.append(style_id)
            continue
        clone = copy.deepcopy(source_style)
        target.styles.element.append(clone)
        target_styles[style_id] = clone
        cloned[style_id] = clone
        imported.append(style_id)
    numbering_report = _copy_numbering(source, target, list(cloned.values()))
    conflicts.extend(numbering_report["conflicts"])
    missing.extend(numbering_report["missing"])
    missing.extend(broken_dependencies)
    if conflicts or missing:
        return _report("blocked", imported, reused, missing, conflicts, started, "Style dependency import could not be validated.", numbering_report)
    target.save(str(target_path))
    return _report("success", imported, reused, [], [], started, "", numbering_report)


def _dependency_closure(source_styles: Dict[str, Any], roots: Iterable[str]) -> tuple[list[str], list[str]]:
    ordered: list[str] = []
    missing: list[str] = []
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(style_id: str) -> None:
        if style_id in visited:
            return
        if style_id in visiting:
            missing.append(f"cycle:{style_id}")
            return
        style = source_styles.get(style_id)
        if style is None:
            missing.append(style_id)
            return
        visiting.add(style_id)
        for child in style:
            if etree.QName(child).localname in {"basedOn", "next", "link"}:
                dependency = _attr_local(child, "val")
                if dependency:
                    visit(dependency)
        visiting.remove(style_id)
        visited.add(style_id)
        ordered.append(style_id)

    for root in sorted(set(roots)):
        visit(root)
    return ordered, sorted(set(missing))


def _copy_numbering(source: Any, target: Any, cloned_styles: list[Any]) -> Dict[str, Any]:
    num_ids = {
        _attr_local(element, "val")
        for style in cloned_styles
        for element in style.iter()
        if etree.QName(element).localname == "numId" and _attr_local(element, "val") not in {None, "0"}
    }
    if not num_ids:
        return {"imported_num_ids": [], "imported_abstract_num_ids": [], "conflicts": [], "missing": []}
    try:
        source_root = source.part.numbering_part.element
        target_root = target.part.numbering_part.element
    except Exception:
        return {"imported_num_ids": [], "imported_abstract_num_ids": [], "conflicts": [], "missing": sorted(num_ids)}
    source_nums = {_attr_local(item, "numId"): item for item in source_root if etree.QName(item).localname == "num"}
    target_nums = {_attr_local(item, "numId"): item for item in target_root if etree.QName(item).localname == "num"}
    source_abstracts = {_attr_local(item, "abstractNumId"): item for item in source_root if etree.QName(item).localname == "abstractNum"}
    target_abstracts = {_attr_local(item, "abstractNumId"): item for item in target_root if etree.QName(item).localname == "abstractNum"}
    imported_nums: list[str] = []
    imported_abstracts: list[str] = []
    conflicts: list[Dict[str, Any]] = []
    missing: list[str] = []
    for num_id in sorted(num_ids, key=int):
        source_num = source_nums.get(num_id)
        if source_num is None:
            missing.append(f"numId:{num_id}")
            continue
        abstract_id = next((_attr_local(child, "val") for child in source_num if etree.QName(child).localname == "abstractNumId"), None)
        source_abstract = source_abstracts.get(abstract_id)
        if abstract_id is None or source_abstract is None:
            missing.append(f"abstractNumId:{abstract_id}")
            continue
        existing_abstract = target_abstracts.get(abstract_id)
        if existing_abstract is None:
            target_root.append(copy.deepcopy(source_abstract))
            imported_abstracts.append(str(abstract_id))
        elif _canonical(existing_abstract) != _canonical(source_abstract):
            conflicts.append({"code": "abstract_numbering_conflict", "abstract_num_id": abstract_id})
        existing_num = target_nums.get(num_id)
        if existing_num is None:
            target_root.append(copy.deepcopy(source_num))
            imported_nums.append(str(num_id))
        elif _canonical(existing_num) != _canonical(source_num):
            conflicts.append({"code": "numbering_id_conflict", "num_id": num_id})
    return {
        "imported_num_ids": imported_nums,
        "imported_abstract_num_ids": imported_abstracts,
        "conflicts": conflicts,
        "missing": missing,
    }


def _style_id(element: Any) -> str:
    return str(_attr_local(element, "styleId") or "")


def _attr_local(element: Any, name: str) -> str | None:
    for key, value in element.attrib.items():
        if etree.QName(key).localname == name:
            return str(value)
    return None


def _canonical(element: Any) -> bytes:
    return etree.tostring(element, method="c14n", with_comments=False)


def _report(
    status: str,
    imported: list[str],
    reused: list[str],
    missing: list[str],
    conflicts: list[Dict[str, Any]],
    started: float,
    message: str,
    numbering: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    return {
        "schema_version": "style-import-report-v1",
        "status": status,
        "message": message,
        "imported_style_ids": imported,
        "reused_style_ids": reused,
        "missing_dependencies": missing,
        "conflicts": conflicts,
        "numbering": numbering or {"imported_num_ids": [], "imported_abstract_num_ids": []},
        "duration_ms": round((time.perf_counter() - started) * 1000, 3),
    }
