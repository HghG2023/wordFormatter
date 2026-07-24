from __future__ import annotations

import json
from typing import Any, Dict

from document_engine.contracts.decision import StructureDecisionRequest


def build_provider_prompt(request: StructureDecisionRequest, blocks: list[Dict[str, Any]] | None = None) -> str:
    """Build a compact provider-neutral prompt without requesting hidden reasoning."""

    selected = blocks if blocks is not None else request.blocks
    payload = {
        "schema_version": request.schema_version,
        "request_hash": request.request_hash,
        "document_summary": request.document_summary,
        "allowed_roles": request.allowed_roles,
        "constraints": request.constraints,
        "blocks": selected,
        "context_windows": [
            window for window in request.context_windows if window.get("source_id") in {block.get("source_id") for block in selected}
        ],
        "rule_evidence": [
            item for item in request.rule_evidence if item.get("source_id") in {block.get("source_id") for block in selected}
        ],
    }
    return (
        "Classify every supplied block into exactly one allowed semantic role. "
        "Tables and figure containers are hard source facts. Do not emit Word style names, "
        "do not rewrite text, and do not include chain-of-thought. Return only the requested "
        "JSON response with short reason_codes.\n"
        + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    )
