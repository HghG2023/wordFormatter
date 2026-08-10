from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

from .contracts import RefinementIntent


_NON_COMPOSABLE_TEXT_WRITERS = {
    "cleanup.replace_text_span_exact", "replace_text_span_exact",
}


def detect_intent_conflicts(intents: Iterable[RefinementIntent]) -> list[dict[str, Any]]:
    """Detect multi-writer span/object conflicts in O(n log n) per source."""

    issues: list[dict[str, Any]] = []
    by_source: dict[str, list[RefinementIntent]] = defaultdict(list)
    by_object: dict[str, list[RefinementIntent]] = defaultdict(list)
    idempotency: dict[str, str] = {}
    for intent in intents:
        for source_id in intent.source_ids:
            address = intent.preconditions.get("table_address")
            suffix = ""
            if isinstance(address, dict):
                suffix = f":r{address.get('row')}:c{address.get('column')}:p{address.get('paragraph', 0)}"
            by_source[f"{source_id}{suffix}"].append(intent)
        if intent.target_object_id:
            by_object[intent.target_object_id].append(intent)
        owner = idempotency.get(intent.idempotency_key)
        if owner and owner != intent.intent_id:
            issues.append({"code": "duplicate_idempotency_key", "intent_ids": sorted([owner, intent.intent_id]), "blocking": True})
        idempotency[intent.idempotency_key] = intent.intent_id
    for source_id, values in by_source.items():
        ranged = sorted((item for item in values if item.text_span is not None), key=lambda item: (item.text_span.start, item.text_span.end, item.intent_id))
        active: RefinementIntent | None = None
        for item in ranged:
            if active is not None and active.text_span.overlaps(item.text_span):
                composable = bool(
                    active.preconditions.get("composable")
                    and item.preconditions.get("composable")
                    and not (
                        active.action == item.action
                        and active.action in _NON_COMPOSABLE_TEXT_WRITERS
                    )
                )
                if not composable:
                    issues.append({
                        "code": "text_span_multi_writer",
                        "source_id": source_id,
                        "intent_ids": [active.intent_id, item.intent_id],
                        "blocking": True,
                    })
            if active is None or item.text_span.end > active.text_span.end:
                active = item
    incompatible_pairs = {
        frozenset({"section.create_landscape", "section.remove"}),
        frozenset({"toc.insert", "toc.replace"}),
        frozenset({"bookmark.add", "bookmark.remove"}),
    }
    for object_id, values in by_object.items():
        for index, left in enumerate(values):
            for right in values[index + 1:]:
                if frozenset({left.action, right.action}) in incompatible_pairs:
                    issues.append({"code": "incompatible_object_operations", "object_id": object_id, "intent_ids": [left.intent_id, right.intent_id], "blocking": True})
    return issues
