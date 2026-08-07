from __future__ import annotations

import json
from typing import Any, Dict

from document_engine.contracts.decision import StructureDecisionRequest


_RESPONSE_EXAMPLE = {
    "decisions": [
        {
            "source_id": "src_example_001",
            "role": "heading.level_2",
            "level": 2,
            "confidence": 0.96,
            "reason_codes": ["numbered_heading"],
            "alternatives": [],
        },
        {
            "source_id": "src_example_002",
            "role": "paragraph.normal",
            "level": None,
            "confidence": 0.91,
            "reason_codes": ["body_prose"],
            "alternatives": [],
        },
    ],
    "warnings": [],
}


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
    hierarchy_instructions = []
    if request.constraints.get("heading_hierarchy_mode") == "downgrade_only":
        hierarchy_instructions = [
            "This is a second-pass global heading-hierarchy review. Compare each supplied candidate with "
            "document_summary.heading_hierarchy_review.all_heading_outline.",
            "This pass is downgrade-only: keep the current heading level, choose a numerically deeper heading "
            "level, or choose paragraph.normal. Never promote a candidate to a numerically smaller heading level.",
        ]
    return "\n".join(
        [
            "Classify every supplied block into exactly one allowed semantic role.",
            "Return one valid JSON object only. Do not return Markdown, prose, or chain-of-thought.",
            "The root JSON object must contain exactly two arrays: decisions and warnings.",
            "Produce exactly one decision for every supplied block whose must_decide value is true. "
            "Use each input source_id exactly once and never invent a source_id.",
            "Every decision must contain all six fields, even when their values are null or empty: "
            "source_id (string), role (string), level (integer or null), confidence (number from 0 to 1), "
            "reason_codes (non-empty array of short snake_case strings), and alternatives (array of objects).",
            "For role heading.level_N, level must be the matching integer N from 1 through 6. "
            "For every non-heading role, level must be null.",
            "Choose role only from that block's allowed_roles when present; otherwise use the request allowed_roles. "
            "Tables and figure containers are hard source facts.",
            "Use one to three concise reason_codes based on supplied features or rule evidence. "
            "Do not emit Word style names, do not rewrite source text, and do not omit alternatives when it is empty.",
            "The warnings field must always be present; use an empty array when there are no warnings.",
            *hierarchy_instructions,
            "EXAMPLE JSON OUTPUT (format only; do not copy its source IDs or classifications):",
            json.dumps(_RESPONSE_EXAMPLE, ensure_ascii=False, separators=(",", ":")),
            "INPUT JSON:",
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        ]
    )
