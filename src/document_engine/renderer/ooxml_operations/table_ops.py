from __future__ import annotations

from typing import Any, Dict

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from document_engine.renderer.source_locator import SourceLocator
from document_engine.refinement.micro_typography.table_profile import header_row_count, header_row_selection

from .base import execute_safely, first_source_ref


class TableOperationHandler:
    capabilities = frozenset({"table.layout", "table.header_repeat"})
    composable = True

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            if not isinstance(locator_or_indexes, SourceLocator):
                raise ValueError("Table operations require SourceLocator")
            table = locator_or_indexes.resolve(first_source_ref(operation), expected_kind="table", verify_fingerprint=False)
            value = dict(operation.get("value") or {})
            width_policy = str(value.get("width_policy", "measure"))
            if width_policy not in {"measure", "preserve"}:
                raise ValueError(f"Unsupported table width policy: {width_policy}")
            widths: list[int] = []
            if width_policy == "measure":
                table.autofit = False
                widths = _measured_widths(table)
                _apply_grid_widths(table, widths)
            header_rows = _repeat_header(table, bool(value.get("repeat_header", True)))
            row_policy = str(value.get("row_break_policy", ""))
            if row_policy:
                rows = _apply_simple_row_break_policy(table, row_policy, int(value.get("long_row_character_threshold", 320)))
            else:
                rows = _allow_row_break(table, bool(value.get("allow_row_break", False)))
            actual = {
                "status": "written", "width_policy": width_policy, "grid_widths_twips": widths,
                "header_rows": header_rows, "rows_updated": rows,
            }
            return actual, {"table_delta": 0, "layout_changed": True}, [{"kind": "table", **actual}]

        return execute_safely(operation, run)


class TableProfileOperationHandler:
    capabilities = frozenset({
        "micro_typography.table_profile", "table.cell_alignment",
        "table.paragraph_normalization", "table.header_repeat",
    })
    composable = True

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            if not isinstance(locator_or_indexes, SourceLocator):
                raise ValueError("Table profile operations require SourceLocator")
            table = locator_or_indexes.resolve(first_source_ref(operation), expected_kind="table", verify_fingerprint=False)
            value = dict(operation.get("value") or {})
            profile = dict(value.get("profile") or {})
            if not profile.get("enabled", False):
                return {"status": "reused", "reason": "profile_disabled"}, {}, []
            changed = _apply_style_name(table, profile.get("style_name"))
            header_selection = header_row_selection(table, profile)
            headers = int(header_selection["count"])
            changed += _apply_border_preset(table, str(profile.get("border_preset", "preserve")), headers)
            changed += _set_repeating_header_rows(table, headers if profile.get("repeat_header", True) else 0)
            changed += _apply_row_break_policy(table, profile, headers)
            cell_count = 0
            paragraph_count = 0
            seen_cells: set[Any] = set()
            for row_index, row in enumerate(table.rows):
                for cell in row.cells:
                    if cell._tc in seen_cells:
                        continue
                    seen_cells.add(cell._tc)
                    cell_count += 1
                    changed += _apply_cell_profile(cell, profile)
                    for paragraph in cell.paragraphs:
                        paragraph_count += 1
                        changed += _apply_cell_paragraph_profile(paragraph, profile, header=row_index < headers)
                        for text_run in (node for node in paragraph._p.iter() if etree.QName(node).localname == "r"):
                            changed += _apply_plain_text_run_profile(text_run, profile, row_index < headers)
            header_bold = _apply_validated_header_bold_once(table, profile, header_selection)
            changed += int(header_bold["changed_run_count"])
            actual = {
                "status": "written" if changed else "reused",
                "changed_property_count": changed,
                "header_rows": headers,
                "header_validation": header_selection,
                "header_bold": header_bold,
                "cell_count": cell_count,
                "paragraph_count": paragraph_count,
                "style_name": table.style.name if table.style is not None else None,
                "row_break_policy": profile.get("row_break_policy", "preserve"),
            }
            return actual, {"table_delta": 0, "layout_changed": bool(changed)}, [{"kind": "table_profile", **actual}]

        return execute_safely(operation, run)


def _measured_widths(table: Any, total_twips: int = 8640) -> list[int]:
    column_count = max((len(row.cells) for row in table.rows), default=0)
    if not column_count:
        return []
    scores = [1.0] * column_count
    for row in table.rows:
        for index, cell in enumerate(row.cells[:column_count]):
            values = [line.strip() for line in cell.text.splitlines() if line.strip()]
            longest = max((len(value) for value in values), default=1)
            numeric = bool(values and all(value.replace(".", "", 1).replace("-", "", 1).isdigit() for value in values))
            scores[index] = max(scores[index], min(40.0, longest * (0.75 if numeric else 1.0)))
    minimum = 720
    available = max(0, total_twips - minimum * column_count)
    total_score = sum(scores)
    widths = [minimum + round(available * score / total_score) for score in scores]
    widths[-1] += total_twips - sum(widths)
    return widths


def _apply_grid_widths(table: Any, widths: list[int]) -> None:
    grid = next((child for child in table._tbl if etree.QName(child).localname == "tblGrid"), None)
    if grid is None:
        grid = OxmlElement("w:tblGrid")
        table._tbl.insert(1, grid)
    columns = [child for child in grid if etree.QName(child).localname == "gridCol"]
    while len(columns) < len(widths):
        column = OxmlElement("w:gridCol")
        grid.append(column)
        columns.append(column)
    for column, width in zip(columns, widths):
        column.set(qn("w:w"), str(width))
    for row in table.rows:
        for index, cell in enumerate(row.cells[: len(widths)]):
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_width = next((child for child in tc_pr if etree.QName(child).localname == "tcW"), None)
            if tc_width is None:
                tc_width = OxmlElement("w:tcW")
                tc_pr.append(tc_width)
            tc_width.set(qn("w:w"), str(widths[index]))
            tc_width.set(qn("w:type"), "dxa")


def _repeat_header(table: Any, enabled: bool) -> int:
    if not table.rows:
        return 0
    tr_pr = table.rows[0]._tr.get_or_add_trPr()
    for child in list(tr_pr):
        if etree.QName(child).localname == "tblHeader":
            tr_pr.remove(child)
    if enabled:
        tr_pr.append(OxmlElement("w:tblHeader"))
    return 1 if enabled else 0


def _allow_row_break(table: Any, allowed: bool) -> int:
    for row in table.rows:
        tr_pr = row._tr.get_or_add_trPr()
        for child in list(tr_pr):
            if etree.QName(child).localname == "cantSplit":
                tr_pr.remove(child)
        if not allowed:
            tr_pr.append(OxmlElement("w:cantSplit"))
    return len(table.rows)


def _apply_simple_row_break_policy(table: Any, policy: str, threshold: int) -> int:
    if policy not in {"allow", "avoid", "auto", "preserve"}:
        raise ValueError(f"Unsupported table row break policy: {policy}")
    if policy == "preserve":
        return 0
    updated = 0
    for index, row in enumerate(table.rows):
        allowed = policy == "allow" or (policy == "auto" and index > 0 and sum(len(cell.text) for cell in _unique_row_cells(row)) >= max(1, threshold))
        tr_pr = row._tr.get_or_add_trPr()
        existing = [child for child in tr_pr if etree.QName(child).localname == "cantSplit"]
        if allowed and existing:
            for child in existing:
                tr_pr.remove(child)
                updated += 1
        elif not allowed and not existing:
            tr_pr.append(OxmlElement("w:cantSplit"))
            updated += 1
    return updated


def _apply_style_name(table: Any, style_name: Any) -> int:
    if not style_name:
        return 0
    requested = str(style_name)
    current = table.style.name if table.style is not None else ""
    if current == requested:
        return 0
    styles = getattr(getattr(table.part, "document", None), "styles", None)
    matches = [style for style in styles or [] if getattr(style, "name", None) == requested and getattr(style, "type", None) == 3]
    if len(matches) != 1:
        raise ValueError(f"Configured table style is not uniquely available: {requested}")
    table.style = matches[0]
    return 1


def _set_repeating_header_rows(table: Any, count: int) -> int:
    changed = 0
    for index, row in enumerate(table.rows):
        tr_pr = row._tr.get_or_add_trPr()
        existing = [child for child in tr_pr if etree.QName(child).localname == "tblHeader"]
        enabled = index < count
        if enabled and not existing:
            tr_pr.append(OxmlElement("w:tblHeader"))
            changed += 1
        elif not enabled and existing:
            for child in existing:
                tr_pr.remove(child)
                changed += 1
    return changed


def _apply_border_preset(table: Any, preset: str, header_rows: int) -> int:
    if preset in {"", "preserve", "company", "academic"}:
        return 0
    if preset not in {"three_line", "grid", "none"}:
        raise ValueError(f"Unsupported table border preset: {preset}")
    tbl_pr = table._tbl.tblPr
    borders = _child(tbl_pr, "tblBorders")
    changed = 0
    if preset == "grid":
        values = {side: ("single", 4) for side in ("top", "left", "bottom", "right", "insideH", "insideV")}
    elif preset == "none":
        values = {side: ("nil", 0) for side in ("top", "left", "bottom", "right", "insideH", "insideV")}
    else:
        values = {
            "top": ("single", 12), "bottom": ("single", 12),
            "left": ("nil", 0), "right": ("nil", 0),
            "insideH": ("nil", 0), "insideV": ("nil", 0),
        }
    for side, (style, size) in values.items():
        border = _child(borders, side)
        changed += _set_attr(border, "val", style)
        changed += _set_attr(border, "sz", size)
        changed += _set_attr(border, "color", "auto")
    if preset == "three_line" and header_rows:
        seen: set[Any] = set()
        for row in table.rows[:header_rows]:
            for cell in row.cells:
                if cell._tc in seen:
                    continue
                seen.add(cell._tc)
                tc_borders = _child(cell._tc.get_or_add_tcPr(), "tcBorders")
                bottom = _child(tc_borders, "bottom")
                changed += _set_attr(bottom, "val", "single")
                changed += _set_attr(bottom, "sz", 6)
                changed += _set_attr(bottom, "color", "auto")
    return changed


def _apply_row_break_policy(table: Any, profile: dict[str, Any], header_rows: int) -> int:
    policy = str(profile.get("row_break_policy", "preserve"))
    if policy == "preserve":
        return 0
    threshold = max(1, int(profile.get("long_row_character_threshold", 320)))
    changed = 0
    for index, row in enumerate(table.rows):
        if index < header_rows:
            allowed = False
        elif policy == "allow":
            allowed = True
        elif policy == "avoid":
            allowed = False
        else:
            allowed = sum(len(cell.text) for cell in _unique_row_cells(row)) >= threshold
        tr_pr = row._tr.get_or_add_trPr()
        existing = [child for child in tr_pr if etree.QName(child).localname == "cantSplit"]
        if allowed and existing:
            for child in existing:
                tr_pr.remove(child)
                changed += 1
        elif not allowed and not existing:
            tr_pr.append(OxmlElement("w:cantSplit"))
            changed += 1
    return changed


def _apply_cell_profile(cell: Any, profile: dict[str, Any]) -> int:
    tc_pr = cell._tc.get_or_add_tcPr()
    vertical_alignment = str(profile.get("vertical_alignment", "center"))
    changed = 0
    if vertical_alignment != "preserve":
        changed += _set_child_value(tc_pr, "vAlign", "val", vertical_alignment)
    for child in list(tc_pr):
        if etree.QName(child).localname == "noWrap":
            tc_pr.remove(child)
            changed += 1
    margins = dict(profile.get("cell_margins_twips") or {})
    if margins:
        tc_mar = _child(tc_pr, "tcMar")
        for side in ("top", "bottom", "left", "right"):
            if side not in margins:
                continue
            margin = _child(tc_mar, side)
            changed += _set_attr(margin, "w", max(0, int(margins[side])))
            changed += _set_attr(margin, "type", "dxa")
    return changed


def _apply_cell_paragraph_profile(paragraph: Any, profile: dict[str, Any], *, header: bool) -> int:
    p_pr = paragraph._p.get_or_add_pPr()
    requested_alignment = str(profile.get("horizontal_alignment", "center"))
    if requested_alignment == "auto":
        requested_alignment = _automatic_table_alignment(paragraph.text, header=header)
    changed = 0
    if requested_alignment != "preserve":
        changed += _set_child_value(p_pr, "jc", "val", requested_alignment)
    indentation = dict(profile.get("indentation_pt") or {})
    ind = _child(p_pr, "ind")
    changed += _set_attr(ind, "left", _points_to_twips(indentation.get("left", 0)))
    changed += _set_attr(ind, "right", _points_to_twips(indentation.get("right", 0)))
    changed += _set_attr(ind, "firstLine", _points_to_twips(indentation.get("first_line", 0)))
    changed += _remove_attr(ind, "hanging")
    spacing_values = dict(profile.get("paragraph_spacing_pt") or {})
    spacing = _child(p_pr, "spacing")
    changed += _set_attr(spacing, "before", _points_to_twips(spacing_values.get("before", 0)))
    changed += _set_attr(spacing, "after", _points_to_twips(spacing_values.get("after", 0)))
    line_spacing = profile.get("line_spacing", 1.0)
    if line_spacing is not None:
        changed += _set_attr(spacing, "line", round(float(line_spacing) * 240))
        changed += _set_attr(spacing, "lineRule", "auto")
    changed += _set_child_value(p_pr, "snapToGrid", "val", "0")
    if profile.get("clear_tab_stops", True):
        for child in list(p_pr):
            if etree.QName(child).localname == "tabs":
                p_pr.remove(child)
                changed += 1
    return changed


def _apply_plain_text_run_profile(run: Any, profile: dict[str, Any], header: bool) -> int:
    element = run._r if hasattr(run, "_r") else run
    if not any(etree.QName(node).localname == "t" and (node.text or "") for node in element.iter()):
        return 0
    r_pr = next((child for child in element if etree.QName(child).localname == "rPr"), None)
    if r_pr is None:
        r_pr = OxmlElement("w:rPr")
        element.insert(0, r_pr)
    fonts = _child(r_pr, "rFonts")
    changed = 0
    for slot in ("ascii", "hAnsi", "eastAsia", "cs"):
        value = dict(profile.get("fonts") or {}).get(slot)
        if value:
            changed += _set_attr(fonts, slot, value)
    languages = dict(profile.get("languages") or {})
    if languages:
        lang = _child(r_pr, "lang")
        for slot in ("val", "eastAsia", "bidi"):
            if languages.get(slot):
                changed += _set_attr(lang, slot, languages[slot])
    font_size = profile.get("font_size_pt")
    if font_size is not None:
        half_points = round(float(font_size) * 2)
        changed += _set_child_value(r_pr, "sz", "val", half_points)
        changed += _set_child_value(r_pr, "szCs", "val", half_points)
    # Header bold is deliberately handled once per table after top-position
    # validation.  Body bold remains available only through an explicit profile.
    body_values = dict(profile.get("body") or {})
    if not header and "bold" in body_values:
        changed += _set_child_value(r_pr, "b", "val", "1" if body_values["bold"] else "0")
    return changed


def _apply_validated_header_bold_once(
    table: Any,
    profile: dict[str, Any],
    selection: dict[str, Any],
) -> dict[str, Any]:
    header = dict(profile.get("header") or {})
    if "bold" not in header:
        return {"status": "not_requested", "passes": 0, "changed_run_count": 0}
    if not bool(header.get("bold_once", True)):
        return {"status": "disabled", "passes": 0, "changed_run_count": 0}
    count = int(selection.get("count", 0))
    if count <= 0 or not bool(selection.get("position_valid", False)):
        return {
            "status": "skipped",
            "passes": 0,
            "changed_run_count": 0,
            "reason": "No validated leading header row is available.",
        }
    maximum_characters = max(1, int(header.get("max_cell_characters", 48)))
    header_cells = [
        cell
        for row in table.rows[:count]
        for cell in _unique_row_cells(row)
    ]
    longest_cell = max((len(cell.text.strip()) for cell in header_cells), default=0)
    if longest_cell > maximum_characters:
        return {
            "status": "skipped",
            "passes": 0,
            "changed_run_count": 0,
            "reason": "A header cell is too long for safe direct bold without a reflow risk.",
            "longest_cell_characters": longest_cell,
            "limit": maximum_characters,
        }
    changed = 0
    seen_runs: set[Any] = set()
    requested = bool(header["bold"])
    for cell in header_cells:
        for paragraph in cell.paragraphs:
            for run in (node for node in paragraph._p.iter() if etree.QName(node).localname == "r"):
                if run in seen_runs:
                    continue
                seen_runs.add(run)
                if not any(etree.QName(node).localname == "t" and (node.text or "") for node in run.iter()):
                    continue
                r_pr = next((child for child in run if etree.QName(child).localname == "rPr"), None)
                if r_pr is None:
                    r_pr = OxmlElement("w:rPr")
                    run.insert(0, r_pr)
                changed += _set_child_value(r_pr, "b", "val", "1" if requested else "0")
    return {
        "status": "written" if changed else "reused",
        "passes": 1,
        "validated_position": "top",
        "row_count": count,
        "changed_run_count": changed,
        "longest_cell_characters": longest_cell,
        "limit": maximum_characters,
    }


def _automatic_table_alignment(text: str, *, header: bool) -> str:
    if header:
        return "center"
    value = (text or "").strip()
    narrative_punctuation = "。；;！？!?\n"
    return "left" if len(value) > 24 or any(mark in value for mark in narrative_punctuation) else "center"


def _unique_cells(table: Any) -> list[Any]:
    result: list[Any] = []
    seen: set[Any] = set()
    for row in table.rows:
        for cell in row.cells:
            if cell._tc in seen:
                continue
            seen.add(cell._tc)
            result.append(cell)
    return result


def _unique_row_cells(row: Any) -> list[Any]:
    result: list[Any] = []
    seen: set[Any] = set()
    for cell in row.cells:
        if cell._tc in seen:
            continue
        seen.add(cell._tc)
        result.append(cell)
    return result


def _child(parent: Any, local: str) -> Any:
    existing = next((child for child in parent if etree.QName(child).localname == local), None)
    if existing is not None:
        return existing
    child = OxmlElement(f"w:{local}")
    parent.append(child)
    return child


def _set_child_value(parent: Any, local: str, name: str, value: Any) -> int:
    return _set_attr(_child(parent, local), name, value)


def _set_attr(element: Any, name: str, value: Any) -> int:
    key = qn(f"w:{name}")
    requested = str(value)
    if element.get(key) == requested:
        return 0
    element.set(key, requested)
    return 1


def _remove_attr(element: Any, name: str) -> int:
    key = qn(f"w:{name}")
    if key not in element.attrib:
        return 0
    del element.attrib[key]
    return 1


def _points_to_twips(value: Any) -> int:
    return round(float(value) * 20)
