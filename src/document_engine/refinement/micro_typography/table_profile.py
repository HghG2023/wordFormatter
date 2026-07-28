from __future__ import annotations

from typing import Any, Mapping

from lxml import etree


def enabled_table_profile(config: Mapping[str, Any]) -> dict[str, Any] | None:
    value = config.get("table_defaults")
    if not isinstance(value, Mapping) or not bool(value.get("enabled", False)):
        return None
    return dict(value)


def header_row_count(table: Any, profile: Mapping[str, Any]) -> int:
    if not getattr(table, "rows", None):
        return 0
    requested = profile.get("header_rows", "auto")
    if requested != "auto":
        return min(len(table.rows), max(1, int(requested)))
    explicitly_marked = _leading_explicit_header_rows(table)
    if explicitly_marked:
        return explicitly_marked
    # A merged grouping band followed by ordinary column labels is the most
    # common two-level enterprise header.  Do not infer deeper levels.
    if len(table.rows) > 1 and _has_horizontal_merge(table.rows[0]):
        return 2
    return 1


def _leading_explicit_header_rows(table: Any) -> int:
    count = 0
    for row in table.rows:
        tr_pr = row._tr.trPr
        marked = bool(
            tr_pr is not None
            and any(etree.QName(child).localname == "tblHeader" for child in tr_pr)
        )
        if not marked:
            break
        count += 1
    return count


def _has_horizontal_merge(row: Any) -> bool:
    seen: set[Any] = set()
    for cell in row.cells:
        if cell._tc in seen:
            continue
        seen.add(cell._tc)
        tc_pr = cell._tc.tcPr
        if tc_pr is None:
            continue
        for child in tc_pr:
            if etree.QName(child).localname == "gridSpan":
                value = next((item for key, item in child.attrib.items() if etree.QName(key).localname == "val"), "1")
                if int(value) > 1:
                    return True
    return False
