from __future__ import annotations

from typing import Any, Dict

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from document_engine.renderer.source_locator import SourceLocator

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
            table.autofit = False
            widths = _measured_widths(table)
            _apply_grid_widths(table, widths)
            header_rows = _repeat_header(table, bool(value.get("repeat_header", True)))
            rows = _allow_row_break(table, bool(value.get("allow_row_break", False)))
            actual = {"status": "written", "grid_widths_twips": widths, "header_rows": header_rows, "rows_updated": rows}
            return actual, {"table_delta": 0, "layout_changed": True}, [{"kind": "table", **actual}]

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
