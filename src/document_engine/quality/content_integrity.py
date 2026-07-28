from __future__ import annotations

import posixpath
import zipfile
from pathlib import Path
from typing import Any, Dict

from docx import Document
from lxml import etree

from document_engine.input.package_inventory import inspect_docx_package, visible_text_hash


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


PROTECTED_COUNT_FIELDS = [
    "paragraph_count",
    "table_count",
    "image_relationship_count",
    "hyperlink_relationship_count",
    "section_count",
    "field_count",
    "bookmark_count",
]


def compare_content_integrity(source_docx: str | Path, output_docx: str | Path) -> Dict[str, Any]:
    """Compare protected content and validate the complete output package."""

    before = inspect_docx_package(source_docx)
    after = inspect_docx_package(output_docx)
    issues: list[Dict[str, Any]] = []
    before_text = visible_text_hash(source_docx)
    after_text = visible_text_hash(output_docx)
    if before_text != after_text:
        issues.append({"code": "visible_text_hash_changed", "before": before_text, "after": after_text, "blocking": True})
    for field_name in PROTECTED_COUNT_FIELDS:
        if before.get(field_name) != after.get(field_name):
            issues.append(
                {
                    "code": "protected_object_count_changed",
                    "field": field_name,
                    "before": before.get(field_name),
                    "after": after.get(field_name),
                    "blocking": True,
                }
            )
    before_media = {item["part_name"]: item["sha256"] for item in before.get("media", [])}
    after_media = {item["part_name"]: item["sha256"] for item in after.get("media", [])}
    changed_source_media = {
        part_name: {"before": digest, "after": after_media.get(part_name)}
        for part_name, digest in before_media.items()
        if after_media.get(part_name) != digest
    }
    if changed_source_media:
        issues.append(
            {
                "code": "source_media_resources_changed",
                "changed": changed_source_media,
                "blocking": True,
            }
        )
    added_template_media = sorted(set(after_media) - set(before_media))
    package_report = validate_docx_package(output_docx)
    issues.extend(package_report["issues"])
    return {
        "schema_version": "content-integrity-report-v1",
        "status": "failed" if any(item.get("blocking", True) for item in issues) else "passed",
        "text": {"before_hash": before_text, "after_hash": after_text, "identical": before_text == after_text},
        "protected_counts": {
            field_name: {"before": before.get(field_name), "after": after.get(field_name), "identical": before.get(field_name) == after.get(field_name)}
            for field_name in PROTECTED_COUNT_FIELDS
        },
        "media": {
            "before": before_media,
            "after": after_media,
            "source_media_preserved": not changed_source_media,
            "added_template_media": added_template_media,
            "identical": before_media == after_media,
        },
        "package_validation": package_report,
        "issues": issues,
    }


def validate_docx_package(path: str | Path) -> Dict[str, Any]:
    """Validate ZIP/XML, relationships, style dependencies, numbering, and reopenability."""

    issues: list[Dict[str, Any]] = []
    source = Path(path)
    try:
        with zipfile.ZipFile(source) as archive:
            names = set(archive.namelist())
            xml_parts: Dict[str, etree._Element] = {}
            for name in names:
                if not (name.endswith(".xml") or name.endswith(".rels")):
                    continue
                try:
                    xml_parts[name] = etree.fromstring(
                        archive.read(name),
                        parser=etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False),
                    )
                except etree.XMLSyntaxError:
                    issues.append({"code": "xml_part_invalid", "part_name": name, "blocking": True})
            issues.extend(_relationship_issues(names, xml_parts))
            issues.extend(_style_dependency_issues(xml_parts))
            issues.extend(_numbering_issues(xml_parts))
    except (zipfile.BadZipFile, OSError) as exc:
        return {"status": "failed", "reopenable": False, "issues": [{"code": "DOCX_PACKAGE_INVALID", "message": str(exc), "blocking": True}]}
    reopenable = True
    try:
        Document(str(source))
    except Exception as exc:
        reopenable = False
        issues.append({"code": "python_docx_reopen_failed", "message": str(exc), "blocking": True})
    return {"status": "failed" if issues else "passed", "reopenable": reopenable, "issues": issues}


def _relationship_issues(names: set[str], xml_parts: Dict[str, etree._Element]) -> list[Dict[str, Any]]:
    issues: list[Dict[str, Any]] = []
    for rel_name, root in xml_parts.items():
        if not rel_name.endswith(".rels"):
            continue
        base_dir = _relationship_base_dir(rel_name)
        for relation in root.findall(f"{{{REL_NS}}}Relationship"):
            if relation.get("TargetMode") == "External":
                continue
            target = str(relation.get("Target", ""))
            resolved = posixpath.normpath(posixpath.join(base_dir, target.lstrip("/")))
            if resolved not in names:
                issues.append(
                    {
                        "code": "relationship_target_missing",
                        "relationship_part": rel_name,
                        "relationship_id": relation.get("Id"),
                        "target": resolved,
                        "blocking": True,
                    }
                )
    return issues


def _relationship_base_dir(rel_name: str) -> str:
    if rel_name == "_rels/.rels":
        return ""
    marker = "/_rels/"
    prefix, _ = rel_name.split(marker, 1)
    return prefix


def _style_dependency_issues(xml_parts: Dict[str, etree._Element]) -> list[Dict[str, Any]]:
    root = xml_parts.get("word/styles.xml")
    if root is None:
        return [{"code": "styles_part_missing", "blocking": True}]
    style_ids = {_attr_local(style, "styleId") for style in root if etree.QName(style).localname == "style"}
    issues = []
    for style in root:
        if etree.QName(style).localname != "style":
            continue
        owner = _attr_local(style, "styleId")
        for child in style:
            relation = etree.QName(child).localname
            if relation not in {"basedOn", "next", "link"}:
                continue
            dependency = _attr_local(child, "val")
            if dependency and dependency not in style_ids:
                issues.append({"code": "style_dependency_missing", "style_id": owner, "relation": relation, "dependency": dependency, "blocking": True})
    return issues


def _numbering_issues(xml_parts: Dict[str, etree._Element]) -> list[Dict[str, Any]]:
    referenced: set[str] = set()
    for part_name in ("word/document.xml", "word/styles.xml"):
        root = xml_parts.get(part_name)
        if root is None:
            continue
        for element in root.iter():
            if etree.QName(element).localname == "numId":
                value = _attr_local(element, "val")
                if value and value != "0":
                    referenced.add(value)
    numbering = xml_parts.get("word/numbering.xml")
    if not referenced:
        return []
    if numbering is None:
        return [{"code": "numbering_part_missing", "referenced_num_ids": sorted(referenced), "blocking": True}]
    num_to_abstract: Dict[str, str] = {}
    abstracts: set[str] = set()
    for element in numbering:
        local = etree.QName(element).localname
        if local == "abstractNum":
            value = _attr_local(element, "abstractNumId")
            if value:
                abstracts.add(value)
        elif local == "num":
            num_id = _attr_local(element, "numId")
            abstract = next((_attr_local(child, "val") for child in element if etree.QName(child).localname == "abstractNumId"), None)
            if num_id and abstract:
                num_to_abstract[num_id] = abstract
    issues = []
    for num_id in sorted(referenced):
        if num_id not in num_to_abstract:
            issues.append({"code": "numbering_reference_missing", "num_id": num_id, "blocking": True})
        elif num_to_abstract[num_id] not in abstracts:
            issues.append({"code": "abstract_numbering_missing", "num_id": num_id, "abstract_num_id": num_to_abstract[num_id], "blocking": True})
    return issues


def _attr_local(element: Any, name: str) -> str | None:
    for key, value in element.attrib.items():
        if etree.QName(key).localname == name:
            return str(value)
    return None
