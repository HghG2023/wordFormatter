from __future__ import annotations

from typing import Iterable


_STRUCTURAL = frozenset({
    "instrText", "fldChar", "hyperlink", "ins", "del", "moveFrom", "moveTo",
    "sdt", "smartTag", "drawing", "pict", "object", "footnoteReference",
    "endnoteReference", "bookmark", "comment", "omml", "textbox", "tab", "br", "cr",
    "noBreakHyphen", "softHyphen",
})
_TOKEN_TYPES = frozenset({
    "url", "email", "windows_path", "unix_path", "doi", "standard_number",
    "version", "model_identifier", "scientific_number", "number_unit", "code",
    "technical_symbol", "command", "log",
})


def protection_reasons(
    *,
    risk_flags: Iterable[str] = (),
    token_type: str = "",
    xml_space_preserve: bool = False,
    rtl_script: bool = False,
) -> tuple[str, ...]:
    reasons = {f"structure:{value}" for value in risk_flags if value in _STRUCTURAL}
    if token_type in _TOKEN_TYPES:
        reasons.add(f"token:{token_type}")
    if xml_space_preserve:
        reasons.add("xml_space_preserve")
    if rtl_script:
        reasons.add("rtl_conservative")
    return tuple(sorted(reasons))
