from __future__ import annotations

from typing import Any, Mapping

from lxml import etree


def enabled_table_profile(config: Mapping[str, Any]) -> dict[str, Any] | None:
    value = config.get("table_defaults")
    if not isinstance(value, Mapping) or not bool(value.get("enabled", False)):
        return None
    return dict(value)


def header_row_count(table: Any, profile: Mapping[str, Any]) -> int:
    return int(header_row_selection(table, profile)["count"])


def header_row_selection(table: Any, profile: Mapping[str, Any]) -> dict[str, Any]:
    """Select only contiguous top rows that are credible table headers."""

    if not getattr(table, "rows", None):
        return _selection(0, "empty_table", False, "The table has no rows.")
    if str(profile.get("header_position", "top")) != "top":
        return _selection(0, "invalid_position", False, "Only leading rows may be treated as table headers.")
    maximum = min(len(table.rows), max(1, int(profile.get("max_header_rows", 2))))
    requested = profile.get("header_rows", "auto")
    if requested != "auto":
        count = min(maximum, max(1, int(requested)))
        return _selection(count, "explicit_profile", True, "Explicit leading header rows passed the top-position limit.")
    explicitly_marked = _leading_explicit_header_rows(table)
    if explicitly_marked:
        count = min(maximum, explicitly_marked)
        return _selection(count, "existing_tbl_header", True, "Existing repeating headers are contiguous from row zero.")
    # A merged grouping band followed by ordinary column labels is the most
    # common two-level enterprise header.  Do not infer deeper levels.
    if maximum > 1 and len(table.rows) > 1 and _has_horizontal_merge(table.rows[0]) and _looks_like_header_row(table.rows[1]):
        return _selection(2, "merged_grouping_band", True, "A merged top grouping band is followed by a header-like label row.")
    if _looks_like_header_row(table.rows[0]):
        return _selection(1, "top_row_content", True, "The first row has header-like content or formatting.")
    return _selection(0, "not_proven", True, "The first row is not sufficiently header-like; formatting is preserved.")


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


def _looks_like_header_row(row: Any) -> bool:
    cells = _unique_row_cells(row)
    if not cells or _has_vertical_merge_continuation(cells):
        return False
    texts = [cell.text.strip() for cell in cells]
    non_empty = [text for text in texts if text]
    if not non_empty or len(non_empty) / len(texts) < 0.5:
        return False
    if _row_has_header_formatting(cells):
        return True
    keywords = (
        "序号", "编号", "名称", "类别", "项目", "指标", "要求", "结果", "备注", "单位",
        "符合性", "问题", "描述", "原因", "措施", "表头", "字段", "值", "内容", "日期", "代号",
    )
    if any(any(keyword in text for keyword in keywords) for text in non_empty):
        return True
    if len(cells) < 2:
        return False
    return max(len(text) for text in non_empty) <= 40 and sum(len(text) for text in non_empty) / len(non_empty) <= 20


def _row_has_header_formatting(cells: list[Any]) -> bool:
    for cell in cells:
        tc_pr = cell._tc.tcPr
        if tc_pr is not None and any(etree.QName(child).localname == "shd" for child in tc_pr):
            return True
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                if run.text.strip() and run.bold is True:
                    return True
    return False


def _has_vertical_merge_continuation(cells: list[Any]) -> bool:
    for cell in cells:
        tc_pr = cell._tc.tcPr
        if tc_pr is None:
            continue
        for child in tc_pr:
            if etree.QName(child).localname != "vMerge":
                continue
            value = next((item for key, item in child.attrib.items() if etree.QName(key).localname == "val"), "continue")
            if value in {"", "continue"}:
                return True
    return False


def _unique_row_cells(row: Any) -> list[Any]:
    result: list[Any] = []
    seen: set[Any] = set()
    for cell in row.cells:
        if cell._tc in seen:
            continue
        seen.add(cell._tc)
        result.append(cell)
    return result


def _selection(count: int, source: str, position_valid: bool, reason: str) -> dict[str, Any]:
    return {
        "count": count,
        "source": source,
        "position": "top",
        "position_valid": position_valid,
        "reason": reason,
    }
