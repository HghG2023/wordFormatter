from __future__ import annotations

import copy
import hashlib
import os
import posixpath
import zipfile
from pathlib import Path
from typing import Any, Dict

from lxml import etree

from document_engine.quality.content_integrity import validate_docx_package


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"

RELATIONSHIP_KINDS = {
    "header": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/header",
    "footer": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer",
}
TEMPLATE_SETTING_NAMES = {
    "bookFoldPrinting",
    "bookFoldPrintingSheets",
    "bookFoldRevPrinting",
    "characterSpacingControl",
    "compat",
    "defaultTabStop",
    "displayHorizontalDrawingGridEvery",
    "displayVerticalDrawingGridEvery",
    "drawingGridHorizontalOrigin",
    "drawingGridHorizontalSpacing",
    "drawingGridVerticalOrigin",
    "drawingGridVerticalSpacing",
    "evenAndOddHeaders",
    "gutterAtTop",
    "mirrorMargins",
    "themeFontLang",
}


def import_template_package_authority(
    target_docx: str | Path,
    template_docx: str | Path | None,
    *,
    include_header_footer: bool = True,
) -> Dict[str, Any]:
    """Apply template-owned theme, font table, page geometry, headers, and footers.

    Body XML and body relationships remain target-owned.  The operation rewrites a
    temporary ZIP and replaces the target only after package validation succeeds.
    """

    if template_docx is None:
        return {"status": "skipped", "message": "No template DOCX."}
    target_path = Path(target_docx)
    template_path = Path(template_docx)
    if not target_path.exists() or not template_path.exists():
        return {
            "status": "blocked",
            "message": "Target or template DOCX does not exist.",
            "missing": [str(path) for path in (target_path, template_path) if not path.exists()],
        }

    temporary = target_path.with_name(f".{target_path.name}.template-package.docx")
    try:
        target_parts = _read_package(target_path)
        template_parts = _read_package(template_path)
        report = _apply_authority(target_parts, template_parts, include_header_footer=include_header_footer)
        _write_package(temporary, target_parts)
        validation = validate_docx_package(temporary)
        report["validation"] = validation
        if validation["status"] != "passed":
            report.update(status="blocked", message="Template package import failed validation.")
            return report
        os.replace(temporary, target_path)
        report.update(status="success", message="")
        return report
    except Exception as exc:
        return {
            "status": "blocked",
            "message": f"Template package authority could not be applied: {exc}",
            "validation": {"status": "not_run", "issues": []},
        }
    finally:
        if temporary.exists():
            temporary.unlink()


def _apply_authority(
    target: Dict[str, bytes],
    template: Dict[str, bytes],
    *,
    include_header_footer: bool,
) -> Dict[str, Any]:
    target_document = _xml(target, "word/document.xml")
    template_document = _xml(template, "word/document.xml")
    target_rels = _xml(target, "word/_rels/document.xml.rels")
    template_rels = _xml(template, "word/_rels/document.xml.rels")
    target_types = _xml(target, "[Content_Types].xml")
    template_types = _xml(template, "[Content_Types].xml")

    copied_parts: list[Dict[str, str]] = []
    for relationship_kind in ("theme", "fontTable"):
        copied = _replace_singleton_relationship_part(
            target,
            template,
            target_rels,
            template_rels,
            target_types,
            template_types,
            relationship_kind,
        )
        if copied:
            copied_parts.append(copied)
    synchronized_settings = _synchronize_template_settings(
        target,
        template,
        include_header_footer=include_header_footer,
    )

    template_sections = template_document.findall(f".//{{{W_NS}}}sectPr")
    target_sections = target_document.findall(f".//{{{W_NS}}}sectPr")
    if not template_sections:
        raise ValueError("Template document has no section properties.")
    if not target_sections:
        raise ValueError("Target document has no section properties.")

    authoritative_section = copy.deepcopy(template_sections[-1])
    if include_header_footer:
        # Source-owned running furniture must not remain active once the
        # template section references become authoritative.
        for relation in list(target_rels.findall(f"{{{REL_NS}}}Relationship")):
            if relation.get("Type") not in set(RELATIONSHIP_KINDS.values()):
                continue
            source_owned_part = _resolve_target("word/document.xml", str(relation.get("Target", "")))
            _remove_part_tree(target, source_owned_part)
            _remove_content_type(target_types, source_owned_part)
            target_rels.remove(relation)
    reference_id_map: Dict[str, str] = {}
    header_footer_parts: list[Dict[str, str]] = []
    copy_map: Dict[str, str] = {}
    for child in authoritative_section:
        local = etree.QName(child).localname
        if local not in {"headerReference", "footerReference"}:
            continue
        if not include_header_footer:
            continue
        source_rid = child.get(f"{{{R_NS}}}id")
        if not source_rid:
            continue
        if source_rid not in reference_id_map:
            relation = _relationship_by_id(template_rels, source_rid)
            expected = RELATIONSHIP_KINDS["header" if local == "headerReference" else "footer"]
            if relation is None or relation.get("Type") != expected:
                raise ValueError(f"Template section relationship is missing or has the wrong type: {source_rid}")
            source_part = _resolve_target("word/document.xml", str(relation.get("Target", "")))
            ordinal = 1 + sum(1 for item in header_footer_parts if item["kind"] == local)
            stem = "header" if local == "headerReference" else "footer"
            destination_part = f"word/{stem}_template_{ordinal}.xml"
            _remove_part_tree(target, destination_part)
            _copy_part_tree(
                template,
                target,
                template_types,
                target_types,
                source_part,
                destination_part,
                f"template_{stem}_{ordinal}",
                copy_map,
            )
            new_rid = _next_relationship_id(target_rels)
            new_relation = etree.Element(f"{{{REL_NS}}}Relationship")
            new_relation.set("Id", new_rid)
            new_relation.set("Type", expected)
            new_relation.set("Target", posixpath.relpath(destination_part, "word"))
            target_rels.append(new_relation)
            reference_id_map[source_rid] = new_rid
            header_footer_parts.append(
                {"kind": local, "source_part": source_part, "target_part": destination_part, "relationship_id": new_rid}
            )
        child.set(f"{{{R_NS}}}id", reference_id_map[source_rid])

    for target_section in target_sections:
        replacement = _merge_section_authority(
            authoritative_section,
            target_section,
            include_header_footer=include_header_footer,
        )
        parent = target_section.getparent()
        parent.replace(target_section, replacement)

    target["word/document.xml"] = _serialize(target_document)
    target["word/_rels/document.xml.rels"] = _serialize(target_rels)
    target["[Content_Types].xml"] = _serialize(target_types)
    return {
        "schema_version": "template-package-import-report-v1",
        "status": "pending_validation",
        "template_section_count": len(template_sections),
        "target_section_count": len(target_sections),
        "section_source": "last_template_section",
        "header_footer_policy": "template" if include_header_footer else "source_preserved",
        "copied_global_parts": copied_parts,
        "synchronized_settings": synchronized_settings,
        "copied_header_footer_parts": header_footer_parts,
    }


def _merge_section_authority(authoritative: Any, target: Any, *, include_header_footer: bool) -> Any:
    """Import template furniture without erasing planned section semantics."""

    replacement = copy.deepcopy(authoritative)
    if not include_header_footer:
        furniture_names = {"headerReference", "footerReference", "titlePg"}
        for child in list(replacement):
            if etree.QName(child).localname in furniture_names:
                replacement.remove(child)
        references = [
            copy.deepcopy(child)
            for child in target
            if etree.QName(child).localname in {"headerReference", "footerReference"}
        ]
        for child in reversed(references):
            replacement.insert(0, child)
        title_page = next(
            (copy.deepcopy(child) for child in target if etree.QName(child).localname == "titlePg"),
            None,
        )
        if title_page is not None:
            replacement.append(title_page)
    structural_overrides: list[Any] = []
    for child in target:
        local = etree.QName(child).localname
        if local in {"pgNumType", "type"}:
            structural_overrides.append(copy.deepcopy(child))
        elif local == "pgSz" and _attr_local(child, "orient") == "landscape":
            structural_overrides.append(copy.deepcopy(child))
    for override in structural_overrides:
        local = etree.QName(override).localname
        existing = next((child for child in replacement if etree.QName(child).localname == local), None)
        if existing is None:
            replacement.append(override)
        else:
            replacement.replace(existing, override)
    return replacement


def _attr_local(element: Any, name: str) -> str | None:
    for key, value in element.attrib.items():
        if etree.QName(key).localname == name:
            return str(value)
    return None


def _synchronize_template_settings(
    target: Dict[str, bytes],
    template: Dict[str, bytes],
    *,
    include_header_footer: bool,
) -> list[str]:
    """Copy only layout/font-resolution settings, never workflow/protection state."""

    part_name = "word/settings.xml"
    if part_name not in target or part_name not in template:
        return []
    target_root = etree.fromstring(target[part_name], parser=_parser())
    template_root = etree.fromstring(template[part_name], parser=_parser())
    changed: list[str] = []
    for local_name in sorted(TEMPLATE_SETTING_NAMES):
        if local_name == "evenAndOddHeaders" and not include_header_footer:
            continue
        target_children = [child for child in target_root if etree.QName(child).localname == local_name]
        template_children = [child for child in template_root if etree.QName(child).localname == local_name]
        if len(target_children) == len(template_children) and all(
            _canonical(actual) == _canonical(expected)
            for actual, expected in zip(target_children, template_children)
        ):
            continue
        insertion_index = target_root.index(target_children[0]) if target_children else len(target_root)
        for child in target_children:
            target_root.remove(child)
        for offset, child in enumerate(template_children):
            target_root.insert(insertion_index + offset, copy.deepcopy(child))
        changed.append(local_name)
    target[part_name] = _serialize(target_root)
    return changed


def _replace_singleton_relationship_part(
    target: Dict[str, bytes],
    template: Dict[str, bytes],
    target_rels: Any,
    template_rels: Any,
    target_types: Any,
    template_types: Any,
    kind: str,
) -> Dict[str, str] | None:
    source_relation = _relationship_by_kind(template_rels, kind)
    if source_relation is None:
        return None
    source_part = _resolve_target("word/document.xml", str(source_relation.get("Target", "")))
    target_relation = _relationship_by_kind(target_rels, kind)
    if target_relation is None:
        destination_part = _unique_part_name(target, source_part, f"template_{kind}")
        target_relation = etree.Element(f"{{{REL_NS}}}Relationship")
        target_relation.set("Id", _next_relationship_id(target_rels))
        target_relation.set("Type", str(source_relation.get("Type", "")))
        target_relation.set("Target", posixpath.relpath(destination_part, "word"))
        target_rels.append(target_relation)
        action = "imported"
    else:
        destination_part = _resolve_target("word/document.xml", str(target_relation.get("Target", "")))
        action = "replaced"
    _copy_part_tree(
        template,
        target,
        template_types,
        target_types,
        source_part,
        destination_part,
        f"template_{kind}",
        {},
    )
    return {"kind": kind, "action": action, "source_part": source_part, "target_part": destination_part}


def _copy_part_tree(
    source_package: Dict[str, bytes],
    target_package: Dict[str, bytes],
    source_types: Any,
    target_types: Any,
    source_part: str,
    destination_part: str,
    prefix: str,
    copy_map: Dict[str, str],
) -> None:
    if source_part in copy_map:
        return
    if source_part not in source_package:
        raise ValueError(f"Template relationship target is missing: {source_part}")
    copy_map[source_part] = destination_part
    target_package[destination_part] = source_package[source_part]
    _copy_content_type(source_types, target_types, source_part, destination_part)

    source_rels_name = _relationship_part_name(source_part)
    if source_rels_name not in source_package:
        return
    relationships = etree.fromstring(source_package[source_rels_name], parser=_parser())
    for relation in relationships.findall(f"{{{REL_NS}}}Relationship"):
        if relation.get("TargetMode") == "External":
            continue
        source_child = _resolve_target(source_part, str(relation.get("Target", "")))
        destination_child = copy_map.get(source_child)
        if destination_child is None:
            destination_child = _unique_part_name(target_package, source_child, prefix)
            _copy_part_tree(
                source_package,
                target_package,
                source_types,
                target_types,
                source_child,
                destination_child,
                prefix,
                copy_map,
            )
        relation.set("Target", posixpath.relpath(destination_child, posixpath.dirname(destination_part)))
    target_package[_relationship_part_name(destination_part)] = _serialize(relationships)


def _copy_content_type(source_types: Any, target_types: Any, source_part: str, destination_part: str) -> None:
    source_name = f"/{source_part}"
    destination_name = f"/{destination_part}"
    source_override = next(
        (item for item in source_types.findall(f"{{{CT_NS}}}Override") if item.get("PartName") == source_name),
        None,
    )
    if source_override is not None:
        existing = next(
            (item for item in target_types.findall(f"{{{CT_NS}}}Override") if item.get("PartName") == destination_name),
            None,
        )
        if existing is None:
            existing = etree.Element(f"{{{CT_NS}}}Override")
            existing.set("PartName", destination_name)
            target_types.append(existing)
        existing.set("ContentType", str(source_override.get("ContentType", "")))
        return
    extension = posixpath.splitext(source_part)[1].lstrip(".").lower()
    source_default = next(
        (item for item in source_types.findall(f"{{{CT_NS}}}Default") if str(item.get("Extension", "")).lower() == extension),
        None,
    )
    if source_default is None:
        raise ValueError(f"Template content type is missing for part: {source_part}")
    target_default = next(
        (item for item in target_types.findall(f"{{{CT_NS}}}Default") if str(item.get("Extension", "")).lower() == extension),
        None,
    )
    if target_default is None:
        target_default = copy.deepcopy(source_default)
        target_types.insert(0, target_default)


def _remove_content_type(types: Any, part_name: str) -> None:
    normalized = f"/{part_name}"
    for item in list(types.findall(f"{{{CT_NS}}}Override")):
        if item.get("PartName") == normalized:
            types.remove(item)


def _remove_part_tree(package: Dict[str, bytes], part_name: str) -> None:
    package.pop(part_name, None)
    package.pop(_relationship_part_name(part_name), None)


def _unique_part_name(package: Dict[str, bytes], source_part: str, prefix: str) -> str:
    directory = posixpath.dirname(source_part)
    basename = posixpath.basename(source_part)
    stem, extension = posixpath.splitext(basename)
    source_key = hashlib.sha256(source_part.encode("utf-8")).hexdigest()[:8]
    # The namespace and digest make the path deterministic and practically
    # collision-free. Re-running the import replaces, rather than grows, parts.
    return posixpath.join(directory, f"_wordformatter_{prefix}_{stem}_{source_key}{extension}")


def _relationship_by_id(root: Any, relationship_id: str) -> Any | None:
    return next(
        (item for item in root.findall(f"{{{REL_NS}}}Relationship") if item.get("Id") == relationship_id),
        None,
    )


def _relationship_by_kind(root: Any, kind: str) -> Any | None:
    suffix = f"/{kind}"
    return next(
        (item for item in root.findall(f"{{{REL_NS}}}Relationship") if str(item.get("Type", "")).endswith(suffix)),
        None,
    )


def _next_relationship_id(root: Any) -> str:
    used = {str(item.get("Id", "")) for item in root.findall(f"{{{REL_NS}}}Relationship")}
    number = 1
    while f"rId{number}" in used:
        number += 1
    return f"rId{number}"


def _resolve_target(owner_part: str, target: str) -> str:
    if target.startswith("/"):
        return posixpath.normpath(target.lstrip("/"))
    return posixpath.normpath(posixpath.join(posixpath.dirname(owner_part), target))


def _relationship_part_name(part_name: str) -> str:
    return posixpath.join(posixpath.dirname(part_name), "_rels", f"{posixpath.basename(part_name)}.rels")


def _read_package(path: Path) -> Dict[str, bytes]:
    with zipfile.ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _write_package(path: Path, parts: Dict[str, bytes]) -> None:
    if path.exists():
        path.unlink()
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, payload in parts.items():
            archive.writestr(name, payload)


def _xml(parts: Dict[str, bytes], name: str) -> Any:
    if name not in parts:
        raise ValueError(f"Required DOCX part is missing: {name}")
    return etree.fromstring(parts[name], parser=_parser())


def _parser() -> etree.XMLParser:
    return etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)


def _serialize(root: Any) -> bytes:
    return etree.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)


def _canonical(root: Any) -> bytes:
    clone = copy.deepcopy(root)
    etree.cleanup_namespaces(clone)
    return etree.tostring(clone, method="c14n", exclusive=True, with_comments=False)
