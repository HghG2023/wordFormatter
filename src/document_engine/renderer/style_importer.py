from __future__ import annotations

import copy
import hashlib
import os
import posixpath
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable

from docx import Document
from lxml import etree

from document_engine.quality.content_integrity import validate_docx_package


STYLE_CONFLICT_POLICIES = {"replace-template-owned", "block"}
DEFAULT_STYLE_TYPES = ("paragraph", "character", "table", "numbering")


def import_template_style_dependencies(
    target_docx: str | Path,
    template_docx: str | Path | None,
    style_bindings: Dict[str, Any],
    *,
    conflict_policy: str = "replace-template-owned",
) -> Dict[str, Any]:
    """Atomically make template-owned styles and numbering authoritative by ID."""

    started = time.perf_counter()
    if conflict_policy not in STYLE_CONFLICT_POLICIES:
        raise ValueError(f"Unsupported style conflict policy: {conflict_policy}")
    if template_docx is None:
        return _report(
            status="skipped",
            started=started,
            conflict_policy=conflict_policy,
            message="No template DOCX; target styles were catalogued in place.",
        )
    target_path = Path(target_docx)
    template_path = Path(template_docx)
    if not target_path.exists() or not template_path.exists():
        return _report(
            status="blocked",
            started=started,
            conflict_policy=conflict_policy,
            message="Target or template DOCX does not exist.",
            missing=[str(path) for path in (target_path, template_path) if not path.exists()],
        )

    source = Document(str(template_path))
    target = Document(str(target_path))
    source_styles, source_style_duplicates, source_style_without_id = _index_styles(source)
    target_styles, target_style_duplicates, target_style_without_id = _index_styles(target)
    conflicts: list[Dict[str, Any]] = []
    missing: list[str] = []
    conflicts.extend(_duplicate_conflicts("template", "style_id", source_style_duplicates))
    conflicts.extend(_duplicate_conflicts("target", "style_id", target_style_duplicates))
    if source_style_without_id:
        missing.append("template_style_id:<missing>")
    if target_style_without_id:
        missing.append("target_style_id:<missing>")

    template_defaults, default_issues = _template_default_styles(source_styles)
    conflicts.extend(default_issues)
    requested = {
        str(item.get("style_id", "")).strip()
        for item in style_bindings.get("bindings", [])
        if str(item.get("style_id", "")).strip()
        and item.get("binding_source") != "configured_fallback"
    }
    furniture_style_ids = _template_header_footer_style_ids(template_path)
    roots = requested | set(template_defaults.values()) | furniture_style_ids
    missing.extend(sorted(f"styleId:{style_id}" for style_id in requested if style_id not in source_styles))
    missing.extend(sorted(f"styleId:{style_id}" for style_id in furniture_style_ids if style_id not in source_styles))

    source_numbering = _numbering_root(source)
    target_numbering = _numbering_root(target)
    source_nums, source_abstracts, source_numbering_issues = _index_numbering(source_numbering, "template")
    target_nums, target_abstracts, target_numbering_issues = _index_numbering(target_numbering, "target")
    conflicts.extend(source_numbering_issues)
    conflicts.extend(target_numbering_issues)

    closure: list[str] = []
    num_ids: set[str] = set()
    abstract_ids: set[str] = set()
    while True:
        closure, broken_dependencies = _dependency_closure(source_styles, roots)
        missing.extend(f"styleId:{style_id}" for style_id in broken_dependencies)
        num_ids = _style_num_ids(source_styles, closure)
        new_style_roots: set[str] = set()
        abstract_ids = set()
        for num_id in sorted(num_ids, key=_numeric_sort_key):
            source_num = source_nums.get(num_id)
            if source_num is None:
                missing.append(f"numId:{num_id}")
                continue
            abstract_id = _abstract_id_for_num(source_num)
            if not abstract_id:
                missing.append(f"abstractNumId:<missing-for-numId:{num_id}>")
                continue
            abstract_ids.add(abstract_id)
            source_abstract = source_abstracts.get(abstract_id)
            if source_abstract is None:
                missing.append(f"abstractNumId:{abstract_id}")
                continue
            new_style_roots.update(_numbering_style_references(source_abstract))
        unresolved_roots = new_style_roots - roots
        if not unresolved_roots:
            break
        roots.update(unresolved_roots)

    style_actions: list[Dict[str, Any]] = []
    imported: list[str] = []
    reused: list[str] = []
    replaced: list[str] = []
    replacements: list[Dict[str, Any]] = []
    style_name_conflicts = _plan_style_name_conflicts(source_styles, target_styles, closure, conflict_policy)
    conflicts.extend(style_name_conflicts["conflicts"])
    for style_id in closure:
        source_style = source_styles[style_id]
        existing = target_styles.get(style_id)
        if existing is None:
            imported.append(style_id)
            style_actions.append({"action": "import", "style_id": style_id, "source": source_style})
        elif _canonical(existing) == _canonical(source_style):
            reused.append(style_id)
        elif conflict_policy == "block":
            conflicts.append(
                {
                    "code": "style_id_conflict",
                    "style_id": style_id,
                    "existing": _element_identity(existing),
                    "template": _element_identity(source_style),
                }
            )
        else:
            replaced.append(style_id)
            replacements.append(_replacement_record("style", style_id, existing, source_style))
            style_actions.append(
                {"action": "replace", "style_id": style_id, "source": source_style, "target": existing}
            )

    numbering_plan = _plan_numbering(
        num_ids,
        abstract_ids,
        source_nums,
        source_abstracts,
        target_nums,
        target_abstracts,
        conflict_policy,
    )
    conflicts.extend(numbering_plan["conflicts"])
    missing.extend(numbering_plan["missing"])
    missing = sorted(set(missing))

    if conflicts or missing:
        return _report(
            status="blocked",
            started=started,
            conflict_policy=conflict_policy,
            message="Style dependency import failed preflight; the target file was not modified.",
            missing=missing,
            conflicts=conflicts,
            numbering=numbering_plan["report"],
            furniture_style_ids=sorted(furniture_style_ids),
        )

    for action in style_actions:
        clone = copy.deepcopy(action["source"])
        if action["action"] == "replace":
            _replace_in_place(target.styles.element, action["target"], clone)
        else:
            target.styles.element.append(clone)
    renamed_conflicting_styles = _apply_style_name_conflict_plan(style_name_conflicts)
    demoted_defaults = _demote_non_template_defaults(target, template_defaults)
    _apply_numbering_plan(target_numbering, numbering_plan)
    doc_defaults = _apply_doc_defaults(source, target)

    changed = bool(
        style_actions
        or renamed_conflicting_styles
        or demoted_defaults
        or numbering_plan["actions"]
        or doc_defaults["changed"]
    )
    temporary = target_path.with_name(f".{target_path.name}.style-import.docx")
    validation: Dict[str, Any]
    try:
        if changed:
            if temporary.exists():
                temporary.unlink()
            target.save(str(temporary))
            validation_path = temporary
        else:
            validation_path = target_path
        validation = _validate_applied_state(
            validation_path,
            source_styles,
            closure,
            template_defaults,
            source_nums,
            source_abstracts,
            num_ids,
            abstract_ids,
            _doc_defaults(source),
        )
        if validation["status"] != "passed":
            return _report(
                status="blocked",
                started=started,
                conflict_policy=conflict_policy,
                message="Style import validation failed; the target file was not modified.",
                imported=imported,
                reused=reused,
                replaced=replaced,
                demoted=demoted_defaults,
                replacements=replacements,
                numbering=numbering_plan["report"],
                doc_defaults=doc_defaults,
                furniture_style_ids=sorted(furniture_style_ids),
                renamed_conflicting_styles=renamed_conflicting_styles,
                validation=validation,
            )
        if changed:
            os.replace(temporary, target_path)
    except Exception as exc:
        validation = {
            "status": "failed",
            "issues": [{"code": "style_import_validation_exception", "message": str(exc), "blocking": True}],
        }
        return _report(
            status="blocked",
            started=started,
            conflict_policy=conflict_policy,
            message="Style import could not be saved and validated; the target file was not modified.",
            imported=imported,
            reused=reused,
            replaced=replaced,
            demoted=demoted_defaults,
            replacements=replacements,
            numbering=numbering_plan["report"],
            doc_defaults=doc_defaults,
            furniture_style_ids=sorted(furniture_style_ids),
            renamed_conflicting_styles=renamed_conflicting_styles,
            validation=validation,
        )
    finally:
        if temporary.exists():
            temporary.unlink()

    return _report(
        status="success",
        started=started,
        conflict_policy=conflict_policy,
        message="",
        imported=imported,
        reused=reused,
        replaced=replaced,
        demoted=demoted_defaults,
        replacements=replacements,
        numbering=numbering_plan["report"],
        doc_defaults=doc_defaults,
        furniture_style_ids=sorted(furniture_style_ids),
        renamed_conflicting_styles=renamed_conflicting_styles,
        validation=validation,
    )


def _dependency_closure(source_styles: Dict[str, Any], roots: Iterable[str]) -> tuple[list[str], list[str]]:
    ordered: list[str] = []
    missing: list[str] = []
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(style_id: str) -> None:
        if style_id in visited:
            return
        if style_id in visiting:
            # Word paragraph/character style pairs commonly link to each other.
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


def _template_default_styles(source_styles: Dict[str, Any]) -> tuple[Dict[str, str], list[Dict[str, Any]]]:
    defaults: Dict[str, str] = {}
    issues: list[Dict[str, Any]] = []
    for style_type in DEFAULT_STYLE_TYPES:
        candidates = sorted(
            style_id
            for style_id, style in source_styles.items()
            if _style_type(style) == style_type and _is_on(_attr_local(style, "default"))
        )
        if len(candidates) != 1:
            issues.append(
                {
                    "code": "template_default_style_invalid",
                    "style_type": style_type,
                    "style_ids": candidates,
                    "expected_count": 1,
                }
            )
        else:
            defaults[style_type] = candidates[0]
    return defaults, issues


def _plan_numbering(
    num_ids: set[str],
    abstract_ids: set[str],
    source_nums: Dict[str, Any],
    source_abstracts: Dict[str, Any],
    target_nums: Dict[str, Any],
    target_abstracts: Dict[str, Any],
    conflict_policy: str,
) -> Dict[str, Any]:
    actions: list[Dict[str, Any]] = []
    conflicts: list[Dict[str, Any]] = []
    missing: list[str] = []
    report: Dict[str, Any] = {
        "imported_num_ids": [],
        "reused_num_ids": [],
        "replaced_num_ids": [],
        "imported_abstract_num_ids": [],
        "reused_abstract_num_ids": [],
        "replaced_abstract_num_ids": [],
        "replacements": [],
        "conflicts": conflicts,
        "missing": missing,
    }
    for kind, identifiers, source_index, target_index in (
        ("abstractNum", abstract_ids, source_abstracts, target_abstracts),
        ("num", num_ids, source_nums, target_nums),
    ):
        for identifier in sorted(identifiers, key=_numeric_sort_key):
            source_element = source_index.get(identifier)
            if source_element is None:
                missing.append(f"{'abstractNumId' if kind == 'abstractNum' else 'numId'}:{identifier}")
                continue
            target_element = target_index.get(identifier)
            prefix = "abstract_num" if kind == "abstractNum" else "num"
            if target_element is None:
                report[f"imported_{prefix}_ids"].append(identifier)
                actions.append({"action": "import", "kind": kind, "id": identifier, "source": source_element})
            elif _canonical(target_element) == _canonical(source_element):
                report[f"reused_{prefix}_ids"].append(identifier)
            elif conflict_policy == "block":
                conflicts.append(
                    {
                        "code": "abstract_numbering_conflict" if kind == "abstractNum" else "numbering_id_conflict",
                        "abstract_num_id" if kind == "abstractNum" else "num_id": identifier,
                    }
                )
            else:
                report[f"replaced_{prefix}_ids"].append(identifier)
                report["replacements"].append(_replacement_record(kind, identifier, target_element, source_element))
                actions.append(
                    {
                        "action": "replace",
                        "kind": kind,
                        "id": identifier,
                        "source": source_element,
                        "target": target_element,
                    }
                )
    return {"actions": actions, "conflicts": conflicts, "missing": missing, "report": report}


def _apply_numbering_plan(target_root: Any | None, plan: Dict[str, Any]) -> None:
    if not plan["actions"]:
        return
    if target_root is None:
        raise ValueError("Target numbering part is missing.")
    for action in plan["actions"]:
        clone = copy.deepcopy(action["source"])
        if action["action"] == "replace":
            _replace_in_place(target_root, action["target"], clone)
        elif action["kind"] == "abstractNum":
            _insert_abstract_numbering(target_root, clone)
        else:
            _insert_numbering_instance(target_root, clone)


def _validate_applied_state(
    path: Path,
    source_styles: Dict[str, Any],
    closure: list[str],
    template_defaults: Dict[str, str],
    source_nums: Dict[str, Any],
    source_abstracts: Dict[str, Any],
    num_ids: set[str],
    abstract_ids: set[str],
    expected_doc_defaults: Any | None,
) -> Dict[str, Any]:
    issues: list[Dict[str, Any]] = []
    applied = Document(str(path))
    applied_styles, duplicates, without_id = _index_styles(applied)
    issues.extend(_duplicate_conflicts("output", "style_id", duplicates))
    if without_id:
        issues.append({"code": "output_style_id_missing", "blocking": True})
    for style_id in closure:
        actual = applied_styles.get(style_id)
        expected = source_styles[style_id]
        if actual is None:
            issues.append({"code": "applied_style_missing", "style_id": style_id, "blocking": True})
            continue
        if _style_type(actual) != _style_type(expected) or _style_name(actual) != _style_name(expected):
            issues.append(
                {
                    "code": "applied_style_identity_mismatch",
                    "style_id": style_id,
                    "expected": _element_identity(expected),
                    "actual": _element_identity(actual),
                    "blocking": True,
                }
            )
        if _canonical(actual) != _canonical(expected):
            issues.append({"code": "applied_style_definition_mismatch", "style_id": style_id, "blocking": True})
        expected_name = _normalized_style_name(_style_name(expected))
        duplicate_name_ids = sorted(
            candidate_id
            for candidate_id, candidate in applied_styles.items()
            if candidate_id != style_id and _normalized_style_name(_style_name(candidate)) == expected_name
        )
        if expected_name and duplicate_name_ids:
            issues.append(
                {
                    "code": "applied_template_style_name_ambiguous",
                    "style_id": style_id,
                    "style_name": _style_name(expected),
                    "conflicting_style_ids": duplicate_name_ids,
                    "blocking": True,
                }
            )
    for style_type, expected_id in template_defaults.items():
        actual_ids = sorted(
            style_id
            for style_id, style in applied_styles.items()
            if _style_type(style) == style_type and _is_on(_attr_local(style, "default"))
        )
        if actual_ids != [expected_id]:
            issues.append(
                {
                    "code": "output_default_style_invalid",
                    "style_type": style_type,
                    "expected_style_id": expected_id,
                    "actual_style_ids": actual_ids,
                    "blocking": True,
                }
            )
    actual_doc_defaults = _doc_defaults(applied)
    if expected_doc_defaults is None:
        if actual_doc_defaults is not None:
            issues.append({"code": "applied_doc_defaults_unexpected", "blocking": True})
    elif actual_doc_defaults is None:
        issues.append({"code": "applied_doc_defaults_missing", "blocking": True})
    elif _canonical(actual_doc_defaults) != _canonical(expected_doc_defaults):
        issues.append({"code": "applied_doc_defaults_mismatch", "blocking": True})
    applied_numbering = _numbering_root(applied)
    applied_nums, applied_abstracts, numbering_issues = _index_numbering(applied_numbering, "output")
    issues.extend({**issue, "blocking": True} for issue in numbering_issues)
    for kind, identifiers, expected_index, actual_index in (
        ("abstractNumId", abstract_ids, source_abstracts, applied_abstracts),
        ("numId", num_ids, source_nums, applied_nums),
    ):
        for identifier in sorted(identifiers, key=_numeric_sort_key):
            actual = actual_index.get(identifier)
            expected = expected_index.get(identifier)
            if actual is None or expected is None:
                issues.append({"code": "applied_numbering_missing", "kind": kind, "id": identifier, "blocking": True})
            elif _canonical(actual) != _canonical(expected):
                issues.append({"code": "applied_numbering_mismatch", "kind": kind, "id": identifier, "blocking": True})
    package_report = validate_docx_package(path)
    issues.extend(package_report.get("issues", []))
    return {
        "status": "failed" if issues else "passed",
        "reopenable": package_report.get("reopenable", True),
        "package_validation": package_report,
        "issues": issues,
    }


def _demote_non_template_defaults(target: Any, template_defaults: Dict[str, str]) -> list[str]:
    demoted: list[str] = []
    for style in target.styles.element:
        if etree.QName(style).localname != "style":
            continue
        style_type = _style_type(style)
        if style_type not in template_defaults or not _is_on(_attr_local(style, "default")):
            continue
        style_id = _style_id(style)
        if style_id == template_defaults[style_type]:
            continue
        _remove_attr_local(style, "default")
        demoted.append(style_id)
    return sorted(set(demoted))


def _plan_style_name_conflicts(
    source_styles: Dict[str, Any],
    target_styles: Dict[str, Any],
    closure: Iterable[str],
    conflict_policy: str,
) -> Dict[str, Any]:
    closure_ids = set(closure)
    source_names: Dict[str, list[str]] = {}
    for style_id in closure_ids:
        normalized = _normalized_style_name(_style_name(source_styles[style_id]))
        if normalized:
            source_names.setdefault(normalized, []).append(style_id)
    conflicts: list[Dict[str, Any]] = []
    actions: list[Dict[str, Any]] = []
    for normalized, source_ids in source_names.items():
        if len(source_ids) > 1:
            conflicts.append(
                {
                    "code": "template_style_name_ambiguous",
                    "style_name": _style_name(source_styles[source_ids[0]]),
                    "style_ids": sorted(source_ids),
                    "blocking": True,
                }
            )
            continue
        owner_id = source_ids[0]
        for target_id, target_style in target_styles.items():
            if target_id == owner_id or target_id in closure_ids:
                continue
            if _normalized_style_name(_style_name(target_style)) != normalized:
                continue
            if conflict_policy == "block":
                conflicts.append(
                    {
                        "code": "style_name_conflict",
                        "template_style_id": owner_id,
                        "target_style_id": target_id,
                        "style_name": _style_name(target_style),
                        "blocking": True,
                    }
                )
            else:
                actions.append(
                    {
                        "target": target_style,
                        "template_style_id": owner_id,
                        "target_style_id": target_id,
                        "old_name": _style_name(target_style),
                        "new_name": f"Source {_style_name(target_style)} [{target_id}]",
                    }
                )
    return {"actions": actions, "conflicts": conflicts}


def _apply_style_name_conflict_plan(plan: Dict[str, Any]) -> list[Dict[str, str]]:
    applied: list[Dict[str, str]] = []
    for action in plan["actions"]:
        name = next(
            (child for child in action["target"] if etree.QName(child).localname == "name"),
            None,
        )
        if name is None:
            raise ValueError(f"Target style has no name element: {action['target_style_id']}")
        for key in list(name.attrib):
            if etree.QName(key).localname == "val":
                name.set(key, action["new_name"])
                break
        applied.append({key: value for key, value in action.items() if key != "target"})
    return applied


def _normalized_style_name(value: str) -> str:
    return " ".join(str(value or "").split()).casefold()


def _doc_defaults(document: Any) -> Any | None:
    return next(
        (child for child in document.styles.element if etree.QName(child).localname == "docDefaults"),
        None,
    )


def _template_header_footer_style_ids(path: Path) -> set[str]:
    """Collect styles actually used by the template section furniture we copy."""

    w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    r_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    rel_ns = "http://schemas.openxmlformats.org/package/2006/relationships"
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        document = etree.fromstring(archive.read("word/document.xml"), parser=parser)
        relationships = etree.fromstring(archive.read("word/_rels/document.xml.rels"), parser=parser)
        sections = document.findall(f".//{{{w_ns}}}sectPr")
        if not sections:
            return set()
        relation_index = {
            str(item.get("Id", "")): item
            for item in relationships.findall(f"{{{rel_ns}}}Relationship")
        }
        style_ids: set[str] = set()
        for reference in sections[-1]:
            if etree.QName(reference).localname not in {"headerReference", "footerReference"}:
                continue
            relationship_id = reference.get(f"{{{r_ns}}}id")
            relation = relation_index.get(str(relationship_id or ""))
            if relation is None:
                continue
            target = str(relation.get("Target", ""))
            part_name = posixpath.normpath(posixpath.join("word", target)) if not target.startswith("/") else target.lstrip("/")
            if part_name not in names:
                continue
            root = etree.fromstring(archive.read(part_name), parser=parser)
            for element in root.iter():
                if etree.QName(element).localname not in {"pStyle", "rStyle", "tblStyle"}:
                    continue
                value = _attr_local(element, "val")
                if value:
                    style_ids.add(value)
        return style_ids


def _apply_doc_defaults(source: Any, target: Any) -> Dict[str, Any]:
    """Make the template's inherited run and paragraph defaults authoritative."""

    expected = _doc_defaults(source)
    existing = _doc_defaults(target)
    if expected is None:
        if existing is None:
            return {"changed": False, "action": "absent_in_both"}
        target.styles.element.remove(existing)
        return {"changed": True, "action": "removed"}
    if existing is not None and _canonical(existing) == _canonical(expected):
        return {"changed": False, "action": "reused", "sha256": _canonical_hash(expected)}
    clone = copy.deepcopy(expected)
    if existing is None:
        target.styles.element.insert(0, clone)
        action = "imported"
    else:
        _replace_in_place(target.styles.element, existing, clone)
        action = "replaced"
    return {"changed": True, "action": action, "sha256": _canonical_hash(expected)}


def _index_styles(document: Any) -> tuple[Dict[str, Any], list[str], bool]:
    index: Dict[str, Any] = {}
    duplicates: list[str] = []
    without_id = False
    for style in document.styles.element:
        if etree.QName(style).localname != "style":
            continue
        style_id = _style_id(style)
        if not style_id:
            without_id = True
        elif style_id in index:
            duplicates.append(style_id)
        else:
            index[style_id] = style
    return index, sorted(set(duplicates)), without_id


def _index_numbering(root: Any | None, owner: str) -> tuple[Dict[str, Any], Dict[str, Any], list[Dict[str, Any]]]:
    nums: Dict[str, Any] = {}
    abstracts: Dict[str, Any] = {}
    duplicate_nums: list[str] = []
    duplicate_abstracts: list[str] = []
    if root is not None:
        for element in root:
            local = etree.QName(element).localname
            if local == "num":
                identifier = str(_attr_local(element, "numId") or "")
                if identifier in nums:
                    duplicate_nums.append(identifier)
                else:
                    nums[identifier] = element
            elif local == "abstractNum":
                identifier = str(_attr_local(element, "abstractNumId") or "")
                if identifier in abstracts:
                    duplicate_abstracts.append(identifier)
                else:
                    abstracts[identifier] = element
    issues = _duplicate_conflicts(owner, "num_id", duplicate_nums)
    issues.extend(_duplicate_conflicts(owner, "abstract_num_id", duplicate_abstracts))
    return nums, abstracts, issues


def _duplicate_conflicts(owner: str, kind: str, identifiers: Iterable[str]) -> list[Dict[str, Any]]:
    return [
        {"code": f"duplicate_{kind}", "owner": owner, kind: identifier, "blocking": True}
        for identifier in sorted(set(identifiers), key=_numeric_sort_key)
    ]


def _numbering_root(document: Any) -> Any | None:
    try:
        return document.part.numbering_part.element
    except Exception:
        return None


def _style_num_ids(source_styles: Dict[str, Any], closure: Iterable[str]) -> set[str]:
    return {
        str(value)
        for style_id in closure
        for element in source_styles[style_id].iter()
        if etree.QName(element).localname == "numId"
        for value in [_attr_local(element, "val")]
        if value not in {None, "0"}
    }


def _numbering_style_references(abstract: Any) -> set[str]:
    return {
        str(value)
        for element in abstract.iter()
        if etree.QName(element).localname == "pStyle"
        for value in [_attr_local(element, "val")]
        if value
    }


def _abstract_id_for_num(num: Any) -> str | None:
    return next(
        (_attr_local(child, "val") for child in num if etree.QName(child).localname == "abstractNumId"),
        None,
    )


def _replace_in_place(parent: Any, existing: Any, replacement: Any) -> None:
    parent.insert(parent.index(existing), replacement)
    parent.remove(existing)


def _insert_abstract_numbering(root: Any, element: Any) -> None:
    for index, child in enumerate(root):
        if etree.QName(child).localname in {"num", "numIdMac"}:
            root.insert(index, element)
            return
    root.append(element)


def _insert_numbering_instance(root: Any, element: Any) -> None:
    for index, child in enumerate(root):
        if etree.QName(child).localname == "numIdMac":
            root.insert(index, element)
            return
    root.append(element)


def _style_id(element: Any) -> str:
    return str(_attr_local(element, "styleId") or "")


def _style_type(element: Any) -> str:
    return str(_attr_local(element, "type") or "")


def _style_name(element: Any) -> str:
    return str(
        next(
            (_attr_local(child, "val") for child in element if etree.QName(child).localname == "name"),
            "",
        )
        or ""
    )


def _attr_local(element: Any, name: str) -> str | None:
    for key, value in element.attrib.items():
        if etree.QName(key).localname == name:
            return str(value)
    return None


def _remove_attr_local(element: Any, name: str) -> None:
    for key in list(element.attrib):
        if etree.QName(key).localname == name:
            del element.attrib[key]


def _is_on(value: str | None) -> bool:
    return str(value or "").lower() in {"1", "true", "on"}


def _canonical(element: Any) -> bytes:
    clone = copy.deepcopy(element)
    etree.cleanup_namespaces(clone)
    return etree.tostring(clone, method="c14n", exclusive=True, with_comments=False)


def _canonical_hash(element: Any) -> str:
    return hashlib.sha256(_canonical(element)).hexdigest()


def _element_identity(element: Any) -> Dict[str, Any]:
    return {
        "style_type": _style_type(element),
        "style_name": _style_name(element),
        "sha256": _canonical_hash(element),
    }


def _replacement_record(kind: str, identifier: str, old: Any, new: Any) -> Dict[str, Any]:
    return {
        "kind": kind,
        "id": identifier,
        "old": _element_identity(old),
        "new": _element_identity(new),
    }


def _numeric_sort_key(value: Any) -> tuple[int, int | str]:
    text = str(value)
    try:
        return 0, int(text)
    except ValueError:
        return 1, text


def _empty_numbering_report() -> Dict[str, Any]:
    return {
        "imported_num_ids": [],
        "reused_num_ids": [],
        "replaced_num_ids": [],
        "imported_abstract_num_ids": [],
        "reused_abstract_num_ids": [],
        "replaced_abstract_num_ids": [],
        "replacements": [],
        "conflicts": [],
        "missing": [],
    }


def _report(
    *,
    status: str,
    started: float,
    conflict_policy: str,
    message: str,
    imported: list[str] | None = None,
    reused: list[str] | None = None,
    replaced: list[str] | None = None,
    demoted: list[str] | None = None,
    replacements: list[Dict[str, Any]] | None = None,
    missing: list[str] | None = None,
    conflicts: list[Dict[str, Any]] | None = None,
    numbering: Dict[str, Any] | None = None,
    doc_defaults: Dict[str, Any] | None = None,
    furniture_style_ids: list[str] | None = None,
    renamed_conflicting_styles: list[Dict[str, str]] | None = None,
    validation: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    return {
        "schema_version": "style-import-report-v2",
        "status": status,
        "message": message,
        "conflict_policy": conflict_policy,
        "imported_style_ids": imported or [],
        "reused_style_ids": reused or [],
        "replaced_style_ids": replaced or [],
        "demoted_default_style_ids": demoted or [],
        "replacements": replacements or [],
        "missing_dependencies": missing or [],
        "conflicts": conflicts or [],
        "numbering": numbering or _empty_numbering_report(),
        "doc_defaults": doc_defaults or {"changed": False, "action": "not_run"},
        "furniture_style_ids": furniture_style_ids or [],
        "renamed_conflicting_styles": renamed_conflicting_styles or [],
        "validation": validation or {"status": "not_run", "issues": []},
        "duration_ms": round((time.perf_counter() - started) * 1000, 3),
    }
