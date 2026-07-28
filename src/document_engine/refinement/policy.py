from __future__ import annotations

from typing import Iterable


HIGH_RISK_CODES = {
    "document_protected", "digitally_signed_package", "macro_enabled_package", "broken_complex_field",
    "unclosed_complex_field", "revision", "content_control", "ole_object", "text_box",
}


def automatic_writes_allowed(risk_codes: Iterable[str], *, strict: bool = True) -> tuple[bool, list[str]]:
    reasons = sorted(set(risk_codes) & HIGH_RISK_CODES)
    if reasons:
        return False, reasons
    return True, []


def on_failure_for(risk: str, *, strict: bool) -> str:
    if risk in {"high", "critical"} or strict:
        return "rollback_group"
    return "review"
