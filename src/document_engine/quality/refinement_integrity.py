from __future__ import annotations

import hashlib
import posixpath
import re
import zipfile
from pathlib import Path
from typing import Any, Dict

from lxml import etree

from document_engine.input.package_inventory import inspect_docx_package
from document_engine.refinement.contracts import RefinementPlan, TextSpan, aggregate_expected_effects
from document_engine.refinement.native_inventory import build_native_word_inventory
from document_engine.quality.content_integrity import validate_docx_package
from document_engine.utils.wml_text import is_wml, visible_text, visible_token


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = f"{{{W_NS}}}"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def compare_refinement_integrity(source_docx: str | Path, output_docx: str | Path, plan: RefinementPlan) -> Dict[str, Any]:
    """Enforce a declared change budget while protecting business text and media."""

    before_package = inspect_docx_package(source_docx)
    after_package = inspect_docx_package(output_docx)
    before_inventory = build_native_word_inventory(source_docx)
    after_inventory = build_native_word_inventory(output_docx)
    expected = aggregate_expected_effects(plan.intents)
    enforce_unplanned = bool(plan.fail_on_unplanned_change)
    issues: list[Dict[str, Any]] = []
    # Engine-owned infrastructure is outside business block identity on both
    # sides, including when the source is a previous refinement output.
    before_elements = _body_block_elements(source_docx, exclude_generated=True)
    after_elements = _body_block_elements(output_docx, exclude_generated=True)
    before_blocks = _blocks_from_elements(before_elements)
    after_blocks = _blocks_from_elements(after_elements)
    coordinate_maps = [
        _logical_visible_boundaries(element) if kind == "p" else None
        for kind, element in before_elements
    ]
    expected_blocks = _expected_blocks(before_blocks, plan, coordinate_maps=coordinate_maps)
    if [item[0] for item in expected_blocks] != [item[0] for item in after_blocks]:
        issues.append({
            "code": "business_block_structure_changed",
            "before_kinds": [item[0] for item in expected_blocks],
            "after_kinds": [item[0] for item in after_blocks],
            "blocking": enforce_unplanned,
        })
    expected_texts = [item[1] for item in expected_blocks]
    actual_texts = [item[1] for item in after_blocks]
    if expected_texts != actual_texts:
        mismatches = [index for index, pair in enumerate(zip(expected_texts, actual_texts)) if pair[0] != pair[1]]
        mismatches.extend(range(min(len(expected_texts), len(actual_texts)), max(len(expected_texts), len(actual_texts))))
        issues.append({
            "code": "semantic_business_text_changed_outside_plan",
            "mismatch_block_indexes": sorted(set(mismatches))[:50],
            "before_hash": _hash(expected_texts),
            "after_hash": _hash(actual_texts),
            "blocking": enforce_unplanned,
        })
    before_tables = _expected_table_hashes(source_docx, plan)
    after_tables = _table_hashes(output_docx)
    if before_tables != after_tables:
        issues.append({"code": "table_business_text_changed", "before_hash": _hash(before_tables), "after_hash": _hash(after_tables), "blocking": enforce_unplanned})
    before_media = {item["part_name"]: item["sha256"] for item in before_package.get("media", [])}
    after_media = {item["part_name"]: item["sha256"] for item in after_package.get("media", [])}
    if expected.media_invariant and before_media != after_media:
        issues.append({"code": "media_invariant_violated", "blocking": enforce_unplanned})
    before_relationships = _relationship_targets(source_docx)
    after_relationships = _relationship_targets(output_docx)
    before_protected = _protected_semantics(source_docx)
    after_protected = _protected_semantics(output_docx)
    if before_protected != after_protected:
        issues.append({
            "code": "protected_object_semantics_changed",
            "before_hash": _hash(before_protected),
            "after_hash": _hash(after_protected),
            "changed_kinds": sorted(
                key for key in set(before_protected) | set(after_protected)
                if before_protected.get(key) != after_protected.get(key)
            ),
            "blocking": enforce_unplanned,
        })
    relationship_differences = _relationship_differences(source_docx, output_docx)
    unapproved_relationship_differences = [
        item for item in relationship_differences
        if not _relationship_change_allowed(item, expected.relationship_changes)
    ]
    if expected.relationship_invariant and unapproved_relationship_differences:
        issues.append({
            "code": "relationship_target_invariant_violated",
            "changed_parts": sorted({item["part_name"] for item in unapproved_relationship_differences}),
            "unapproved_change_count": len(unapproved_relationship_differences),
            "blocking": enforce_unplanned,
        })
    allow_page_field_removal = any(
        intent.action == "header_footer.set_page_fields"
        and isinstance(intent.value, dict)
        and (
            bool(intent.value.get("suppress_page_fields", False))
            or any(
                isinstance(item, dict) and bool(item.get("suppress_page_fields", False))
                for item in intent.value.get("section_overrides", [])
            )
        )
        for intent in plan.intents
    )
    count_report = _count_budget(
        before_inventory, after_inventory, before_package, after_package, expected,
        blocking=enforce_unplanned, allow_page_field_removal=allow_page_field_removal,
    )
    issues.extend(count_report["issues"])
    package_report = validate_docx_package(output_docx)
    fail_on_package_damage = bool(plan.quality_policy.get("fail_on_package_damage", True))
    for issue in package_report["issues"]:
        issues.append({**issue, "blocking": bool(issue.get("blocking", True) and fail_on_package_damage)})
    return {
        "schema_version": "structural-integrity-report-v1",
        "status": "failed" if any(item.get("blocking", True) for item in issues) else ("review_required" if issues else "passed"),
        "source_sha256": plan.source_sha256,
        "tree_hash": plan.tree_hash,
        "template_hash": plan.template_hash,
        "config_hash": plan.config_hash,
        "visible_text_hash": {
            "before": _hash([item[2] for item in before_blocks]),
            "after": _hash([item[2] for item in after_blocks]),
            "diagnostic_only": True,
        },
        "literal_text_hash": {"before": _hash([item[1] for item in before_blocks]), "after": _hash(actual_texts)},
        "semantic_business_text_hash": {"expected": _hash(expected_texts), "after": _hash(actual_texts)},
        "table_cell_business_text_hash": {"before": _hash(before_tables), "after": _hash(after_tables)},
        "expected_effects": expected.to_dict(),
        "actual_effects": count_report["actual_effects"],
        "media": {"source_preserved": before_media == after_media, "before": before_media, "after": after_media},
        "relationships": {
            "targets_invariant": before_relationships == after_relationships,
            "unapproved_change_count": len(unapproved_relationship_differences),
            "before_hash": _hash(before_relationships),
            "after_hash": _hash(after_relationships),
        },
        "protected_semantics": {
            "invariant": before_protected == after_protected,
            "before_hash": _hash(before_protected),
            "after_hash": _hash(after_protected),
        },
        "package_validation": package_report,
        "issues": issues,
    }


def canonical_package_fingerprint(path: str | Path) -> str:
    """Hash business-relevant parts while ignoring volatile core/app/rsid data."""

    digest = hashlib.sha256()
    ignored = {"docProps/core.xml", "docProps/app.xml"}
    with zipfile.ZipFile(path) as archive:
        for name in sorted(set(archive.namelist()) - ignored):
            if name.endswith("/"):
                continue
            payload = archive.read(name)
            if name.endswith(".xml"):
                try:
                    root = etree.fromstring(payload)
                    for element in root.iter():
                        for key in list(element.attrib):
                            if etree.QName(key).localname.startswith("rsid"):
                                element.attrib.pop(key, None)
                    payload = etree.tostring(root, method="c14n")
                except etree.XMLSyntaxError:
                    pass
            digest.update(name.encode("utf-8"))
            digest.update(b"\0")
            digest.update(payload)
            digest.update(b"\0")
    return f"sha256:{digest.hexdigest()}"


def _body_blocks(path: str | Path, *, exclude_generated: bool = False) -> list[tuple[str, str, str]]:
    return _blocks_from_elements(_body_block_elements(path, exclude_generated=exclude_generated))


def _blocks_from_elements(elements: list[tuple[str, Any]]) -> list[tuple[str, str, str]]:
    return [(kind, _logical_text(element), _plain_visible(element)) for kind, element in elements]


def _body_block_elements(path: str | Path, *, exclude_generated: bool = False) -> list[tuple[str, Any]]:
    with zipfile.ZipFile(path) as archive:
        root = etree.fromstring(archive.read("word/document.xml"))
    body = root.find(f"{W}body")
    output: list[tuple[str, Any]] = []
    if body is None:
        return output
    component_start_ids = {
        str(_attr(node, "id") or "")
        for node in body.iter()
        if is_wml(node, "bookmarkStart")
        and str(_attr(node, "name") or "").startswith("wf_component_")
    }
    component_end_ids = {
        str(_attr(node, "id") or "")
        for node in body.iter() if is_wml(node, "bookmarkEnd")
    }
    valid_component_ids = component_start_ids & component_end_ids
    component_bookmark_ids: set[str] = set()
    for child in body:
        local = etree.QName(child).localname
        starts = {
            str(_attr(node, "id") or "") for node in child.iter()
            if is_wml(node, "bookmarkStart") and str(_attr(node, "id") or "") in valid_component_ids
        }
        ends = {
            str(_attr(node, "id") or "") for node in child.iter()
            if is_wml(node, "bookmarkEnd") and str(_attr(node, "id") or "") in valid_component_ids
        }
        if exclude_generated:
            component_bookmark_ids.update(starts)
        if local not in {"p", "tbl"}:
            component_bookmark_ids.difference_update(ends)
            continue
        if exclude_generated and local == "p" and _attr(child, "rsidR") in {
            "F0F0F0F0", "F0F0F0F1", "F0F0F0F2", "F0F0F0F5", "F0F0F0F6",
        }:
            continue
        if exclude_generated and component_bookmark_ids:
            component_bookmark_ids.difference_update(ends)
            continue
        output.append((local, child))
        component_bookmark_ids.difference_update(ends)
    return output


def compare_post_finalize_integrity(pre_finalize_docx: str | Path, output_docx: str | Path, plan: RefinementPlan) -> Dict[str, Any]:
    """Compare Word's saved package by semantic identity, not volatile OOXML IDs."""

    before_text = _authored_text(pre_finalize_docx)
    after_text = _authored_text(output_docx)
    before_fields = _field_instructions(pre_finalize_docx)
    after_fields = _field_instructions(output_docx)
    before_media = _media_content_multiset(pre_finalize_docx)
    after_media = _media_content_multiset(output_docx)
    before_relationships = _semantic_relationships(pre_finalize_docx)
    after_relationships = _semantic_relationships(output_docx)
    before_sections = _section_semantics(pre_finalize_docx)
    after_sections = _section_semantics(output_docx)
    before_bookmarks = _bookmark_names(pre_finalize_docx)
    after_bookmarks = _bookmark_names(output_docx)
    before_protected = _protected_semantics(pre_finalize_docx)
    after_protected = _protected_semantics(output_docx)
    issues: list[Dict[str, Any]] = []
    if before_text != after_text:
        issues.append({
            "code": "post_finalize_business_text_changed", "blocking": True,
            "before_hash": _hash(before_text), "after_hash": _hash(after_text),
        })
    if before_fields != after_fields:
        issues.append({
            "code": "post_finalize_field_instruction_changed", "blocking": True,
            "before_hash": _hash(before_fields), "after_hash": _hash(after_fields),
        })
    if before_media != after_media:
        issues.append({"code": "post_finalize_media_content_changed", "blocking": True})
    if before_relationships != after_relationships:
        issues.append({
            "code": "post_finalize_relationship_semantics_changed", "blocking": True,
            "before_hash": _hash(before_relationships), "after_hash": _hash(after_relationships),
        })
    if before_sections != after_sections:
        issues.append({
            "code": "post_finalize_section_semantics_changed", "blocking": True,
            "before": before_sections, "after": after_sections,
        })
    if before_bookmarks != after_bookmarks:
        issues.append({
            "code": "post_finalize_bookmark_semantics_changed", "blocking": True,
            "before_hash": _hash(before_bookmarks), "after_hash": _hash(after_bookmarks),
        })
    if before_protected != after_protected:
        issues.append({
            "code": "post_finalize_protected_object_semantics_changed", "blocking": True,
            "before_hash": _hash(before_protected), "after_hash": _hash(after_protected),
        })
    package_report = validate_docx_package(output_docx)
    for issue in package_report.get("issues", []):
        issues.append({**issue, "blocking": bool(issue.get("blocking", True))})
    return {
        "schema_version": "post-finalize-integrity-report-v1",
        "status": "failed" if any(item.get("blocking", True) for item in issues) else "passed",
        "source_sha256": plan.source_sha256,
        "tree_hash": plan.tree_hash,
        "template_hash": plan.template_hash,
        "config_hash": plan.config_hash,
        "business_text_hash": {"before": _hash(before_text), "after": _hash(after_text)},
        "field_instruction_hash": {"before": _hash(before_fields), "after": _hash(after_fields)},
        "media_content_hash": {"before": _hash(before_media), "after": _hash(after_media)},
        "relationship_semantics_hash": {"before": _hash(before_relationships), "after": _hash(after_relationships)},
        "section_semantics": {"before": before_sections, "after": after_sections},
        "bookmark_semantics_hash": {"before": _hash(before_bookmarks), "after": _hash(after_bookmarks)},
        "protected_semantics_hash": {"before": _hash(before_protected), "after": _hash(after_protected)},
        "package_validation": package_report,
        "issues": issues,
    }


def aggregate_integrity_reports(pre_report: Dict[str, Any], post_report: Dict[str, Any]) -> Dict[str, Any]:
    statuses = {str(pre_report.get("status", "failed")), str(post_report.get("status", "failed"))}
    status = "failed" if "failed" in statuses else ("review_required" if "review_required" in statuses else "passed")
    return {
        **dict(pre_report),
        "schema_version": "structural-integrity-report-v2",
        "status": status,
        "pre_finalize": pre_report,
        "post_finalize": post_report,
        "issues": list(pre_report.get("issues", [])) + list(post_report.get("issues", [])),
    }


def _expected_blocks(
    blocks: list[tuple[str, str, str]],
    plan: RefinementPlan,
    *,
    coordinate_maps: list[tuple[list[int], list[int]] | None] | None = None,
) -> list[tuple[str, str, str]]:
    output = [list(item) for item in blocks]
    by_source: dict[str, list] = {}
    for intent in plan.intents:
        if intent.source_ids and intent.text_span is not None:
            by_source.setdefault(intent.source_ids[0], []).append(intent)
    for source_id, intents in by_source.items():
        match = re.fullmatch(r"src_(\d{6})", source_id)
        if not match:
            continue
        block_index = int(match.group(1)) - 1
        if not 0 <= block_index < len(output) or output[block_index][0] != "p":
            continue
        # Planned spans use the shared visible-text coordinate space, while
        # integrity compares logical text containing zero-width field markers.
        # Right-biased starts and left-biased ends preserve existing fields
        # that sit exactly on a span boundary.
        boundaries = coordinate_maps[block_index] if coordinate_maps and block_index < len(coordinate_maps) else None
        value = output[block_index][1] if boundaries is not None else output[block_index][2]
        changed = False
        for intent in sorted(intents, key=lambda item: item.text_span.start, reverse=True):
            span = intent.text_span
            if intent.action.startswith("field.create_"):
                components = intent.value.get("components", []) if isinstance(intent.value, dict) else []
                if components:
                    replacement = "".join(
                        f"⟦FIELD:{str(component['instruction']).split(' ', 1)[0].upper()}⟧"
                        if component.get("instruction") else str(component.get("text", ""))
                        for component in components
                    )
                else:
                    field_type = str(intent.value.get("instruction", "FIELD")).split(" ", 1)[0].upper()
                    replacement = f"⟦FIELD:{field_type}⟧"
            elif intent.action in {"text.replace_span", "cleanup.replace_text_span_exact", "replace_text_span_exact"}:
                replacement = str(intent.value.get("text", ""))
            elif intent.action == "numbering.apply_heading" and intent.value.get("manual_prefix_span"):
                replacement = ""
            else:
                continue
            if boundaries is None:
                logical_start, logical_end = span.start, span.end
            else:
                left, right = boundaries
                if span.end >= len(left) or span.start >= len(right):
                    continue
                logical_start, logical_end = right[span.start], left[span.end]
            value = value[:logical_start] + replacement + value[logical_end:]
            changed = True
        if changed:
            output[block_index][1] = value
    deletion_indexes = []
    for intent in plan.intents:
        if intent.action not in {"cleanup.delete_safe_empty_paragraph", "delete_safe_empty_paragraph"} or not intent.source_ids:
            continue
        match = re.fullmatch(r"src_(\d{6})", intent.source_ids[0])
        if match:
            deletion_indexes.append(int(match.group(1)) - 1)
    for block_index in sorted(set(deletion_indexes), reverse=True):
        if 0 <= block_index < len(output) and output[block_index][0] == "p":
            output.pop(block_index)
    return [tuple(item) for item in output]


def _logical_visible_boundaries(element: Any) -> tuple[list[int], list[int]]:
    """Map visible WML boundaries to logical text while retaining field identity."""

    logical: list[str] = []
    left = [0]
    right = [0]
    field_stack: list[dict[str, Any]] = []
    simple_depth = 0

    def emit_field(instruction: str) -> None:
        field_type = instruction.strip().split(" ", 1)[0].upper() or "FIELD"
        logical.extend(f"⟦FIELD:{field_type}⟧")
        right[-1] = len(logical)

    def emit_visible(token: str, *, authored: bool) -> None:
        for character in token:
            if authored:
                logical.append(character)
            left.append(len(logical))
            right.append(len(logical))

    for event, node in etree.iterwalk(element, events=("start", "end")):
        if event == "end":
            if is_wml(node, "fldSimple"):
                simple_depth = max(0, simple_depth - 1)
            continue
        if is_wml(node, "fldSimple"):
            emit_field(str(_attr(node, "instr") or "FIELD"))
            simple_depth += 1
            continue
        if is_wml(node, "fldChar"):
            kind = str(_attr(node, "fldCharType") or "").casefold()
            if kind == "begin":
                field_stack.append({"instruction": "", "separate": False, "emitted": False})
            elif kind == "separate" and field_stack:
                field_stack[-1]["separate"] = True
                emit_field(str(field_stack[-1]["instruction"]))
                field_stack[-1]["emitted"] = True
            elif kind == "end" and field_stack:
                frame = field_stack.pop()
                if not frame["emitted"]:
                    emit_field(str(frame["instruction"]))
            continue
        if is_wml(node, "instrText"):
            if field_stack:
                field_stack[-1]["instruction"] += node.text or ""
            continue
        token = visible_token(node)
        if token is None:
            continue
        in_field_result = simple_depth > 0 or any(frame["separate"] for frame in field_stack)
        emit_visible(token, authored=not in_field_result)
    return left, right


def _logical_text(element: Any) -> str:
    tokens: list[str] = []
    stack: list[dict[str, Any]] = []
    for node in element.iter():
        local = etree.QName(node).localname
        if is_wml(node, "fldSimple"):
            instruction = _attr(node, "instr") or "FIELD"
            tokens.append(f"⟦FIELD:{instruction.split(' ', 1)[0].upper()}⟧")
            continue
        if is_wml(node, "fldChar"):
            kind = (_attr(node, "fldCharType") or "").lower()
            if kind == "begin":
                stack.append({"instruction": "", "separate": False, "emitted": False})
            elif kind == "separate" and stack:
                stack[-1]["separate"] = True
                field_type = stack[-1]["instruction"].strip().split(" ", 1)[0].upper() or "FIELD"
                tokens.append(f"⟦FIELD:{field_type}⟧")
                stack[-1]["emitted"] = True
            elif kind == "end" and stack:
                frame = stack.pop()
                if not frame["emitted"]:
                    field_type = frame["instruction"].strip().split(" ", 1)[0].upper() or "FIELD"
                    tokens.append(f"⟦FIELD:{field_type}⟧")
            continue
        if is_wml(node, "instrText") and stack:
            stack[-1]["instruction"] += node.text or ""
            continue
        if is_wml(node, "t"):
            if stack and stack[-1]["separate"]:
                continue
            if any(ancestor is not element and etree.QName(ancestor).localname == "fldSimple" for ancestor in node.iterancestors()):
                continue
            tokens.append(node.text or "")
        else:
            token = visible_token(node)
            if token is not None and _is_run_content(node, element):
                tokens.append(token)
    return "".join(tokens)


def _plain_visible(element: Any) -> str:
    return visible_text(element)


def _is_run_content(node: Any, boundary: Any) -> bool:
    return any(
        ancestor is not boundary and etree.QName(ancestor).localname == "r"
        for ancestor in node.iterancestors()
    )


def _table_hashes(path: str | Path) -> list[str]:
    from docx import Document

    data, _ = _table_data(Document(str(path)), exclude_generated=True)
    return [_hash(table) for table in data]


def _expected_table_hashes(path: str | Path, plan: RefinementPlan) -> list[str]:
    from docx import Document

    document = Document(str(path))
    data, addresses = _table_data(document, exclude_generated=True)
    for intent in sorted(
        (item for item in plan.intents if item.action in {"cleanup.replace_text_span_exact", "replace_text_span_exact"}),
        key=lambda item: item.text_span.start if item.text_span else -1,
        reverse=True,
    ):
        if not intent.source_ids or intent.text_span is None:
            continue
        address = intent.preconditions.get("table_address") or (intent.value or {}).get("table_address")
        if not isinstance(address, dict):
            continue
        key = (
            intent.source_ids[0], int(address["row"]), int(address["column"]),
            int(address.get("paragraph", 0)),
        )
        target = addresses.get(key)
        if target is None:
            continue
        table_index, cell_index, paragraph_index = target
        value = data[table_index][cell_index][paragraph_index]
        span = intent.text_span
        expected = str((intent.value or {}).get("expected_text", ""))
        if expected and value[span.start:span.end] != expected:
            continue
        replacement = str((intent.value or {}).get("text", ""))
        data[table_index][cell_index][paragraph_index] = value[:span.start] + replacement + value[span.end:]
    return [_hash(table) for table in data]


def _table_data(
    document: Any, *, exclude_generated: bool = False,
) -> tuple[list[list[list[str]]], dict[tuple[str, int, int, int], tuple[int, int, int]]]:
    from document_engine.input.docx_block_stream import iter_docx_blocks

    data: list[list[list[str]]] = []
    addresses: dict[tuple[str, int, int, int], tuple[int, int, int]] = {}
    generated_elements = _component_generated_elements(document) if exclude_generated else set()
    for block in iter_docx_blocks(document):
        if block.table is None:
            continue
        if block.table._tbl in generated_elements:
            continue
        table_index = len(data)
        cells: list[list[str]] = []
        cell_indexes: dict[Any, int] = {}
        for row_index, row in enumerate(block.table.rows):
            for column_index, cell in enumerate(row.cells):
                if cell._tc not in cell_indexes:
                    cell_indexes[cell._tc] = len(cells)
                    cells.append([_plain_visible(paragraph._p) for paragraph in cell.paragraphs])
                cell_index = cell_indexes[cell._tc]
                for paragraph_index, _ in enumerate(cell.paragraphs):
                    addresses[(block.source_ref.source_id, row_index, column_index, paragraph_index)] = (table_index, cell_index, paragraph_index)
        data.append(cells)
    return data, addresses


def _component_generated_elements(document: Any) -> set[Any]:
    """Return body blocks enclosed by engine-owned component bookmarks."""

    output: set[Any] = set()
    body = document._element.body
    component_start_ids = {
        str(node.get(f"{W}id", ""))
        for node in body.iter()
        if is_wml(node, "bookmarkStart")
        and str(node.get(f"{W}name", "")).startswith("wf_component_")
    }
    component_end_ids = {
        str(child.get(f"{W}id", ""))
        for child in body.iter() if is_wml(child, "bookmarkEnd")
    }
    valid_ids = component_start_ids & component_end_ids
    active_ids: set[str] = set()
    for child in body:
        local = etree.QName(child).localname
        starts = {
            str(node.get(f"{W}id", "")) for node in child.iter()
            if is_wml(node, "bookmarkStart") and str(node.get(f"{W}id", "")) in valid_ids
        }
        ends = {
            str(node.get(f"{W}id", "")) for node in child.iter()
            if is_wml(node, "bookmarkEnd") and str(node.get(f"{W}id", "")) in valid_ids
        }
        active_ids.update(starts)
        if active_ids and local in {"p", "tbl"}:
            output.add(child)
        active_ids.difference_update(ends)
    return output


def _count_budget(
    before_inventory, after_inventory, before_package, after_package, expected, *,
    blocking: bool = True, allow_page_field_removal: bool = False,
) -> Dict[str, Any]:
    before_fields = _field_counts(before_inventory)
    after_fields = _field_counts(after_inventory)
    actual_fields = {key: after_fields.get(key, 0) - before_fields.get(key, 0) for key in sorted(set(before_fields) | set(after_fields)) if after_fields.get(key, 0) != before_fields.get(key, 0)}
    actual = {
        "field_delta": actual_fields,
        "bookmark_delta": len(after_inventory.bookmarks) - len(before_inventory.bookmarks),
        "paragraph_delta": int(after_package.get("paragraph_count", 0)) - int(before_package.get("paragraph_count", 0)),
        "table_delta": int(after_package.get("table_count", 0)) - int(before_package.get("table_count", 0)),
        "section_delta": int(after_package.get("section_count", 0)) - int(before_package.get("section_count", 0)),
        "relationship_delta": (int(after_package.get("image_relationship_count", 0)) + int(after_package.get("hyperlink_relationship_count", 0))) - (int(before_package.get("image_relationship_count", 0)) + int(before_package.get("hyperlink_relationship_count", 0))),
    }
    expected_dict = expected.to_dict()
    issues = []
    for key in ("bookmark_delta", "paragraph_delta", "table_delta", "section_delta", "relationship_delta"):
        if abs(actual[key]) > abs(int(expected_dict.get(key, 0))):
            issues.append({"code": "unplanned_structural_delta", "effect": key, "expected_budget": expected_dict.get(key, 0), "actual": actual[key], "blocking": blocking})
    for field_type, delta in actual_fields.items():
        if allow_page_field_removal and delta < 0 and field_type in {"PAGE", "NUMPAGES", "SECTIONPAGES"}:
            continue
        if abs(delta) > abs(int(expected.field_delta.get(field_type, 0))):
            issues.append({"code": "unplanned_field_delta", "field_type": field_type, "expected_budget": expected.field_delta.get(field_type, 0), "actual": delta, "blocking": blocking})
    return {"actual_effects": actual, "issues": issues}


def _relationship_targets(path: str | Path) -> dict[str, str]:
    """Hash complete relationship tuples, including same-count target changes."""

    with zipfile.ZipFile(path) as archive:
        result: dict[str, str] = {}
        for name in sorted(item for item in archive.namelist() if item.endswith(".rels")):
            root = etree.fromstring(archive.read(name))
            values = sorted(
                (
                    str(node.get("Id", "")), str(node.get("Type", "")),
                    str(node.get("Target", "")), str(node.get("TargetMode", "")),
                )
                for node in root
            )
            result[name] = _hash(values)
        return result


def _relationship_entries(path: str | Path) -> dict[str, set[tuple[str, str, str, str]]]:
    with zipfile.ZipFile(path) as archive:
        return {
            name: {
                (
                    str(node.get("Id", "")), str(node.get("Type", "")),
                    str(node.get("Target", "")), str(node.get("TargetMode", "")),
                )
                for node in etree.fromstring(archive.read(name))
            }
            for name in archive.namelist()
            if name.endswith(".rels")
        }


def _relationship_differences(source: str | Path, target: str | Path) -> list[Dict[str, Any]]:
    before = _relationship_entries(source)
    after = _relationship_entries(target)
    differences: list[Dict[str, Any]] = []
    for part_name in sorted(set(before) | set(after)):
        for value in sorted(before.get(part_name, set()) - after.get(part_name, set())):
            differences.append({"part_name": part_name, "change": "removed", "id": value[0], "type": value[1], "target": value[2], "target_mode": value[3]})
        for value in sorted(after.get(part_name, set()) - before.get(part_name, set())):
            differences.append({"part_name": part_name, "change": "added", "id": value[0], "type": value[1], "target": value[2], "target_mode": value[3]})
    return differences


def _relationship_change_allowed(change: Dict[str, Any], allowed: list[str]) -> bool:
    permitted = set(allowed)
    part_name = str(change.get("part_name", ""))
    relationship_type = str(change.get("type", "")).rsplit("/", 1)[-1]
    if "header_footer" in permitted and (
        relationship_type in {"header", "footer"}
        or bool(re.fullmatch(r"word/_rels/(?:header|footer)[^/]*\.xml\.rels", part_name))
    ):
        return True
    return bool(
        "component_import" in permitted
        and change.get("change") == "added"
        and part_name == "word/_rels/document.xml.rels"
        and relationship_type in {"image", "hyperlink"}
    )


def _field_counts(inventory) -> dict[str, int]:
    output: dict[str, int] = {}
    for item in inventory.fields:
        output[item.field_type] = output.get(item.field_type, 0) + 1
    return output


def _field_type_in(element: Any, field_type: str) -> bool:
    instructions = [(_attr(node, "instr") or "") for node in element.iter() if etree.QName(node).localname == "fldSimple"]
    instructions.extend(node.text or "" for node in element.iter() if etree.QName(node).localname == "instrText")
    return any(value.strip().upper().startswith(field_type.upper()) for value in instructions)


def _authored_text(path: str | Path) -> str:
    """Return WML visible text outside field-result caches, across block boundaries."""

    with zipfile.ZipFile(path) as archive:
        root = etree.fromstring(archive.read("word/document.xml"))
    output: list[str] = []
    stack: list[dict[str, Any]] = []
    simple_depth = 0
    for event, node in etree.iterwalk(root, events=("start", "end")):
        if event == "start" and is_wml(node, "fldSimple"):
            simple_depth += 1
            continue
        if event == "end" and is_wml(node, "fldSimple"):
            simple_depth = max(0, simple_depth - 1)
            continue
        if event != "start":
            continue
        if is_wml(node, "fldChar"):
            kind = (_attr(node, "fldCharType") or "").casefold()
            if kind == "begin":
                stack.append({"separate": False})
            elif kind == "separate" and stack:
                stack[-1]["separate"] = True
            elif kind == "end" and stack:
                stack.pop()
            continue
        if is_wml(node, "instrText"):
            continue
        token = visible_token(node)
        if token is not None and simple_depth == 0 and not any(frame["separate"] for frame in stack):
            output.append(token)
    return "".join(output)


def _field_instructions(path: str | Path) -> list[str]:
    """Return authored field instructions, excluding fields inside TOC caches."""

    output: list[str] = []
    with zipfile.ZipFile(path) as archive:
        for part_name in sorted(
            name for name in archive.namelist()
            if name.startswith("word/") and name.endswith(".xml")
        ):
            try:
                root = etree.fromstring(archive.read(part_name))
            except etree.XMLSyntaxError:
                continue
            stack: list[dict[str, Any]] = []
            for node in root.iter():
                if is_wml(node, "fldSimple"):
                    instruction = " ".join(str(_attr(node, "instr") or "").split())
                    if instruction and not _inside_toc_result(stack):
                        output.append(instruction)
                    continue
                if is_wml(node, "fldChar"):
                    kind = str(_attr(node, "fldCharType") or "").casefold()
                    if kind == "begin":
                        stack.append({"instruction": "", "separate": False, "excluded": _inside_toc_result(stack)})
                    elif kind == "separate" and stack:
                        stack[-1]["separate"] = True
                    elif kind == "end" and stack:
                        frame = stack.pop()
                        instruction = " ".join(str(frame["instruction"]).split())
                        if instruction and not frame["excluded"]:
                            output.append(instruction)
                    continue
                if is_wml(node, "instrText") and stack:
                    stack[-1]["instruction"] += node.text or ""
    return sorted(output)


def _inside_toc_result(stack: list[dict[str, Any]]) -> bool:
    return any(
        bool(frame.get("separate"))
        and str(frame.get("instruction", "")).strip().upper().startswith("TOC")
        for frame in stack
    )


def _media_content_multiset(path: str | Path) -> list[str]:
    with zipfile.ZipFile(path) as archive:
        return sorted(
            f"sha256:{hashlib.sha256(archive.read(name)).hexdigest()}"
            for name in archive.namelist() if name.startswith("word/media/") and not name.endswith("/")
        )


def _semantic_relationships(path: str | Path) -> list[tuple[str, str, str, str]]:
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        output: list[tuple[str, str, str, str]] = []
        for rel_name in sorted(name for name in names if name.endswith(".rels")):
            source_part = _relationship_source_part(rel_name)
            root = etree.fromstring(archive.read(rel_name))
            for node in root:
                relation_type = str(node.get("Type", "")).rsplit("/", 1)[-1]
                if relation_type in {"header", "footer"} or re.fullmatch(
                    r"word/(?:header|footer)[^/]*\.xml", source_part,
                ):
                    # Header/footer package topology is normalized separately
                    # through each section's resolved story signature.
                    continue
                target = str(node.get("Target", ""))
                mode = str(node.get("TargetMode", ""))
                if mode.casefold() == "external":
                    target_semantic = target
                else:
                    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(source_part), target)).lstrip("/")
                    if resolved in names and relation_type == "image":
                        target_semantic = f"sha256:{hashlib.sha256(archive.read(resolved)).hexdigest()}"
                    elif resolved in names and relation_type in {"header", "footer"}:
                        target_semantic = _xml_story_semantic_hash(archive.read(resolved))
                    else:
                        # Stable package parts are semantic by role/path; media
                        # and story parts above deliberately ignore file names.
                        target_semantic = resolved
                output.append((source_part, relation_type, mode.casefold(), target_semantic))
        return sorted(output)


def _protected_semantics(path: str | Path) -> dict[str, list[str]]:
    """Canonical hashes for structures that formatting must not reinterpret."""

    protected_tags = {
        "ins": "revisions", "del": "revisions", "moveFrom": "revisions", "moveTo": "revisions",
        "sdt": "content_controls", "object": "ole_objects",
        "commentRangeStart": "comment_ranges", "commentRangeEnd": "comment_ranges",
        "commentReference": "comment_ranges",
    }
    output: dict[str, list[str]] = {
        "revisions": [], "content_controls": [], "ole_objects": [], "comment_ranges": [],
        "comments": [], "footnotes": [], "endnotes": [], "formulas": [],
        "external_relationships": [], "embedded_payloads": [], "macros": [], "signatures": [],
    }
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        for part_name in sorted(name for name in names if name.startswith("word/") and name.endswith(".xml")):
            try:
                root = etree.fromstring(archive.read(part_name))
            except etree.XMLSyntaxError:
                continue
            if part_name == "word/comments.xml":
                output["comments"].append(_canonical_xml_hash(root))
            if part_name == "word/footnotes.xml":
                output["footnotes"].append(_canonical_xml_hash(root))
            if part_name == "word/endnotes.xml":
                output["endnotes"].append(_canonical_xml_hash(root))
            for node in root.iter():
                local = etree.QName(node).localname
                namespace = etree.QName(node).namespace
                kind = protected_tags.get(local) if namespace == W_NS else None
                if kind:
                    output[kind].append(f"{part_name}:{_canonical_xml_hash(node)}")
                if namespace == "http://schemas.openxmlformats.org/officeDocument/2006/math" and local in {"oMath", "oMathPara"}:
                    output["formulas"].append(f"{part_name}:{_canonical_xml_hash(node)}")
        for rel_name in sorted(name for name in names if name.endswith(".rels")):
            try:
                root = etree.fromstring(archive.read(rel_name))
            except etree.XMLSyntaxError:
                continue
            for node in root:
                if str(node.get("TargetMode", "")).casefold() == "external":
                    output["external_relationships"].append(_hash({
                        "part": rel_name,
                        "type": str(node.get("Type", "")),
                        "target": str(node.get("Target", "")),
                    }))
        for name in sorted(names):
            if name.startswith("word/embeddings/") and not name.endswith("/"):
                output["embedded_payloads"].append(f"sha256:{hashlib.sha256(archive.read(name)).hexdigest()}")
            elif name == "word/vbaProject.bin":
                output["macros"].append(f"sha256:{hashlib.sha256(archive.read(name)).hexdigest()}")
            elif name.startswith("_xmlsignatures/") and not name.endswith("/"):
                output["signatures"].append(f"sha256:{hashlib.sha256(archive.read(name)).hexdigest()}")
    return {key: sorted(values) for key, values in output.items()}


def _canonical_xml_hash(node: Any) -> str:
    clone = etree.fromstring(etree.tostring(node))
    for item in clone.iter():
        for key in list(item.attrib):
            if etree.QName(key).localname.startswith("rsid"):
                item.attrib.pop(key, None)
    payload = etree.tostring(clone, method="c14n")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def _relationship_source_part(rel_name: str) -> str:
    if rel_name == "_rels/.rels":
        return ""
    directory, filename = posixpath.split(rel_name)
    parent = posixpath.dirname(directory)
    return posixpath.join(parent, filename.removesuffix(".rels"))


def _xml_story_semantic_hash(payload: bytes) -> str:
    root = etree.fromstring(payload)
    instructions = []
    for node in root.iter():
        if is_wml(node, "instrText"):
            instructions.append(" ".join((node.text or "").split()))
    return _hash({"authored_text": _authored_text_from_root(root), "instructions": instructions})


def _authored_text_from_root(root: Any) -> str:
    output: list[str] = []
    stack: list[dict[str, bool]] = []
    for node in root.iter():
        if is_wml(node, "fldChar"):
            kind = (_attr(node, "fldCharType") or "").casefold()
            if kind == "begin":
                stack.append({"separate": False})
            elif kind == "separate" and stack:
                stack[-1]["separate"] = True
            elif kind == "end" and stack:
                stack.pop()
            continue
        if is_wml(node, "instrText"):
            continue
        token = visible_token(node)
        if token is not None and not any(frame["separate"] for frame in stack):
            output.append(token)
    return "".join(output)


def _section_semantics(path: str | Path) -> list[Dict[str, Any]]:
    with zipfile.ZipFile(path) as archive:
        root = etree.fromstring(archive.read("word/document.xml"))
        document_relationships = _relationship_map(archive, "word/document.xml")
        output: list[Dict[str, Any]] = []
        for section in (node for node in root.iter() if is_wml(node, "sectPr")):
            page_number = next((child for child in section if is_wml(child, "pgNumType")), None)
            break_type = next((child for child in section if is_wml(child, "type")), None)
            page_size = next((child for child in section if is_wml(child, "pgSz")), None)
            margins = next((child for child in section if is_wml(child, "pgMar")), None)
            columns = next((child for child in section if is_wml(child, "cols")), None)
            column_values = {
                etree.QName(key).localname: value
                for key, value in (columns.attrib.items() if columns is not None else [])
            }
            column_values.setdefault("num", "1")
            page_start = _attr(page_number, "start") if page_number is not None else None
            page_format = _attr(page_number, "fmt") if page_number is not None else None
            if page_number is not None and page_format is None:
                page_format = "decimal"
            output.append({
                "page_number": {"format": page_format, "start": page_start},
                "break_type": _attr(break_type, "val") if break_type is not None else "nextPage",
                "different_first_page": any(is_wml(child, "titlePg") for child in section),
                "header_references": sorted(_attr(child, "type") or "default" for child in section if is_wml(child, "headerReference")),
                "footer_references": sorted(_attr(child, "type") or "default" for child in section if is_wml(child, "footerReference")),
                "header_stories": _section_story_signatures(archive, section, "headerReference", document_relationships),
                "footer_stories": _section_story_signatures(archive, section, "footerReference", document_relationships),
                "page_size": sorted((etree.QName(key).localname, value) for key, value in (page_size.attrib.items() if page_size is not None else [])),
                "margins": sorted((etree.QName(key).localname, value) for key, value in (margins.attrib.items() if margins is not None else [])),
                "columns": sorted(column_values.items()),
            })
        return output


def _section_story_signatures(
    archive: zipfile.ZipFile,
    section: Any,
    reference_name: str,
    document_relationships: dict[str, str],
) -> list[tuple[str, str]]:
    output = []
    for reference in (child for child in section if is_wml(child, reference_name)):
        reference_type = _attr(reference, "type") or "default"
        relationship_id = str(reference.get(f"{{{R_NS}}}id", ""))
        part_name = document_relationships.get(relationship_id, "")
        output.append((reference_type, _story_part_signature(archive, part_name)))
    return sorted(output)


def _relationship_map(archive: zipfile.ZipFile, source_part: str) -> dict[str, str]:
    directory, filename = posixpath.split(source_part)
    rel_name = posixpath.join(directory, "_rels", f"{filename}.rels")
    if rel_name not in archive.namelist():
        return {}
    result = {}
    for node in etree.fromstring(archive.read(rel_name)):
        target = str(node.get("Target", ""))
        result[str(node.get("Id", ""))] = posixpath.normpath(
            posixpath.join(directory, target)
        ).lstrip("/")
    return result


def _story_part_signature(archive: zipfile.ZipFile, part_name: str) -> str:
    names = set(archive.namelist())
    if not part_name or part_name not in names:
        return f"missing:{part_name}"
    relationships = []
    directory, filename = posixpath.split(part_name)
    rel_name = posixpath.join(directory, "_rels", f"{filename}.rels")
    if rel_name in names:
        for node in etree.fromstring(archive.read(rel_name)):
            relationship_type = str(node.get("Type", "")).rsplit("/", 1)[-1]
            mode = str(node.get("TargetMode", "")).casefold()
            target = str(node.get("Target", ""))
            if mode == "external":
                target_semantic = target
            else:
                target_part = posixpath.normpath(posixpath.join(directory, target)).lstrip("/")
                if target_part in names and target_part.startswith("word/media/"):
                    target_semantic = f"sha256:{hashlib.sha256(archive.read(target_part)).hexdigest()}"
                else:
                    target_semantic = target_part
            relationships.append((relationship_type, mode, target_semantic))
    return _hash({
        "story": _xml_story_semantic_hash(archive.read(part_name)),
        "relationships": sorted(relationships),
    })


def _bookmark_names(path: str | Path) -> list[str]:
    inventory = build_native_word_inventory(path)
    return sorted(
        item.name for item in inventory.bookmarks
        if not item.broken and not re.match(r"^_(?:Toc\d+|GoBack)$", item.name, re.IGNORECASE)
    )


def _has_local(element: Any, name: str) -> bool:
    return any(etree.QName(node).localname == name for node in element.iter())


def _attr(element: Any, name: str) -> str | None:
    for key, value in element.attrib.items():
        if etree.QName(key).localname == name:
            return str(value)
    return None


def _hash(value: Any) -> str:
    import json

    return f"sha256:{hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()}"
