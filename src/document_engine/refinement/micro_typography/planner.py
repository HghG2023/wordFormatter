from __future__ import annotations

from collections import defaultdict
from typing import Any, Mapping

from document_engine.utils.hashing import canonical_hash

from .contracts import MicroTypographyAnalysis, MicroTypographyPlan, TextChange
from .table_profile import enabled_table_profile


class MicroTypographyPlanner:
    def __init__(self, config: Mapping[str, Any]) -> None:
        self.config = dict(config)

    def plan(self, analysis: MicroTypographyAnalysis) -> MicroTypographyPlan:
        analysis_hash = canonical_hash(analysis.to_dict(include_text=False))
        result = MicroTypographyPlan(
            source_sha256=analysis.source_sha256,
            config_hash=analysis.config_hash,
            analysis_hash=analysis_hash,
            status="audit_only" if self.config.get("mode") == "audit_only" else "planned",
            review_items=list(analysis.review_items),
            policy_hashes=[item.policy_hash for item in analysis.policies],
        )
        policy_by_span = {item.span_id: item for item in analysis.policies}
        if self.config.get("mode") == "audit_only":
            return result
        intents: list[dict[str, Any]] = []
        table_profile_intents: dict[str, str] = {}
        formatting_by_target: dict[str, list[str]] = defaultdict(list)
        table_profile = enabled_table_profile(self.config)
        if table_profile:
            seen_tables: set[str] = set()
            for paragraph in analysis.paragraphs:
                if paragraph.context.container_type != "table_cell" or paragraph.source_id in seen_tables:
                    continue
                seen_tables.add(paragraph.source_id)
                table_intent = _intent(
                    action="micro.apply_table_profile",
                    source_id=paragraph.source_id,
                    object_id=paragraph.context.container_id or paragraph.context.object_id,
                    span=None,
                    table_address=None,
                    value={"profile": table_profile},
                    preconditions={
                        "composable": True,
                        "required_capabilities": [
                            "micro_typography.table_profile", "table.cell_alignment",
                            "table.paragraph_normalization", "table.header_repeat",
                        ],
                    },
                    expected_effects={"literal_business_text_change_allowed": False, "paragraph_delta": 0, "media_invariant": True, "relationship_invariant": True},
                    reason="Apply the configured document-wide table, cell, paragraph, header, and pagination profile.",
                    target_node_id=paragraph.context.paragraph_id or "",
                    risk="low",
                )
                intents.append(table_intent)
                table_profile_intents[paragraph.source_id] = table_intent["intent_id"]
        for paragraph in analysis.paragraphs:
            target_node_id = paragraph.context.paragraph_id or ""
            for span in paragraph.language_spans:
                policy = policy_by_span[span.span_id]
                if _table_profile_covers_policy(paragraph, policy.properties, table_profile):
                    continue
                if not policy.properties or (span.protected and not _may_format_protected_span(paragraph, span, table_profile, self.config)):
                    continue
                intent = _intent(
                    action="micro.apply_character_profile",
                    source_id=paragraph.source_id,
                    object_id=paragraph.context.object_id,
                    span=span.span.to_dict(),
                    table_address=paragraph.table_address,
                    value={
                        "properties": policy.properties,
                        "policy_hash": policy.policy_hash,
                        "expected_text": paragraph.text[span.span.start:span.span.end],
                    },
                    preconditions={
                        "expected_text_hash": _hash(paragraph.text[span.span.start:span.span.end]),
                        "grapheme_boundary": True,
                        "composable": True,
                        "required_capabilities": ["micro_typography.character_profile", "run_span.split"],
                    },
                    expected_effects={"literal_business_text_change_allowed": False, "paragraph_delta": 0, "media_invariant": True, "relationship_invariant": True},
                    reason="Apply the resolved per-property script/language policy to an exact grapheme-safe span.",
                    target_node_id=target_node_id,
                    risk="low",
                )
                table_dependency = table_profile_intents.get(paragraph.source_id)
                if table_dependency:
                    intent["depends_on"].append(table_dependency)
                intents.append(intent)
                formatting_by_target[_target_key(paragraph.source_id, paragraph.table_address)].append(intent["intent_id"])
        cleanup_by_target: dict[str, list[dict[str, Any]]] = defaultdict(list)
        deletion_intents: list[dict[str, Any]] = []
        for paragraph in analysis.paragraphs:
            for finding in paragraph.cleanup_findings:
                if not finding.safe_to_apply:
                    continue
                if finding.source_span is not None:
                    before = finding.exact_before or ""
                    after = finding.exact_after or ""
                    change = TextChange(
                        change_id=finding.finding_id,
                        source_id=finding.source_id,
                        span=finding.source_span,
                        exact_before=before,
                        exact_after=after,
                        reason=finding.kind,
                        table_address=finding.table_address,
                    )
                    result.exact_change_manifest.append(change)
                    item = _intent(
                        action="cleanup.replace_text_span_exact",
                        source_id=finding.source_id,
                        object_id=finding.object_id,
                        span=finding.source_span.to_dict(),
                        table_address=finding.table_address,
                        value={"expected_text": before, "text": after, "finding_id": finding.finding_id},
                        preconditions={
                            "expected_text_hash": _hash(before), "grapheme_boundary": True,
                            "composable": True, "required_capabilities": ["micro_typography.exact_replace"],
                        },
                        expected_effects={"literal_business_text_change_allowed": before != after, "paragraph_delta": 0, "media_invariant": True, "relationship_invariant": True, "enforcement": "exact"},
                        reason=f"Apply proven-safe cleanup finding {finding.kind} using exact before/after text.",
                        target_node_id=paragraph.context.paragraph_id or "",
                        risk="low",
                    )
                    item["depends_on"].extend(formatting_by_target.get(_target_key(paragraph.source_id, finding.table_address), []))
                    cleanup_by_target[_target_key(paragraph.source_id, finding.table_address)].append(item)
                elif finding.kind in {"spacing_candidate", "redundant_table_cell_empty_paragraph"}:
                    item = _intent(
                        action="cleanup.delete_safe_empty_paragraph",
                        source_id=finding.source_id,
                        object_id=finding.object_id,
                        span=None,
                        table_address=finding.table_address,
                        value={"finding_id": finding.finding_id, "xml_hash": paragraph.xml_hash, "body_order": paragraph.context.logical_position.get("body_order")},
                        preconditions={"xml_hash": paragraph.xml_hash, "required_capabilities": ["micro_typography.safe_paragraph_delete"]},
                        expected_effects={"literal_business_text_change_allowed": False, "paragraph_delta": -1, "media_invariant": True, "relationship_invariant": True, "enforcement": "exact"},
                        reason="Delete only the additional member of a consecutive, plain, structurally unreferenced empty-paragraph run.",
                        target_node_id=paragraph.context.paragraph_id or "",
                        risk="medium",
                    )
                    deletion_intents.append(item)
                    result.expected_paragraph_delta -= 1
        # Exact replacements run right-to-left so original offsets remain valid.
        for key in sorted(cleanup_by_target):
            previous = ""
            for item in sorted(cleanup_by_target[key], key=lambda value: (-int(value["text_span"]["start"]), -int(value["text_span"]["end"]))):
                if previous:
                    item["depends_on"].append(previous)
                previous = item["intent_id"]
                intents.append(item)
        # Body deletions run bottom-to-top so source ids/body positions do not drift.
        previous = ""
        terminal_dependencies = [item["intent_id"] for item in intents]
        for item in sorted(deletion_intents, key=_deletion_sort_key):
            if previous:
                item["depends_on"].append(previous)
            else:
                item["depends_on"].extend(terminal_dependencies)
            item["depends_on"] = sorted(set(item["depends_on"]))
            previous = item["intent_id"]
            intents.append(item)
        result.intents = intents
        return result


def _intent(
    *, action: str, source_id: str, object_id: str, span: dict[str, int] | None,
    table_address: dict[str, int] | None, value: dict[str, Any], preconditions: dict[str, Any],
    expected_effects: dict[str, Any], reason: str, target_node_id: str, risk: str,
) -> dict[str, Any]:
    basis = {
        "action": action, "source": source_id, "object": object_id, "span": span,
        "table_address": table_address, "value": value,
    }
    digest = canonical_hash(basis).split(":", 1)[1]
    if table_address:
        value = {**value, "table_address": dict(table_address)}
        preconditions = {**preconditions, "table_address": dict(table_address)}
    return {
        "intent_id": f"micro_{digest[:20]}",
        "plugin": "micro_typography",
        "action": action,
        "handler": action,
        "domain": "micro_typography" if action.startswith("micro.") else "cleanup",
        "target_object_id": object_id,
        "target_node_id": target_node_id,
        "source_ids": [source_id],
        "anchor": "replace_span" if span else "replace_node",
        "text_span": span,
        "depends_on": [],
        "preconditions": preconditions,
        "expected_effects": expected_effects,
        "risk": risk,
        "on_failure": "rollback_group",
        "idempotency_key": f"idem:{digest}",
        "rollback_group": "rg:micro_typography",
        "rule_id": f"micro_typography.{action}.v2",
        "confidence": 1.0,
        "reason": reason,
        "value": value,
    }


def _target_key(source_id: str, address: dict[str, int] | None) -> str:
    return f"{source_id}:{canonical_hash(address or {})}"


def _hash(value: str) -> str:
    import hashlib

    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def _may_format_protected_span(
    paragraph: Any, span: Any, table_profile: dict[str, Any] | None, config: Mapping[str, Any],
) -> bool:
    structurally_safe = not any(
        reason.startswith("structure:") or reason in {"rtl_conservative", "xml_space_preserve"}
        for reason in span.protection_reasons
    )
    if not structurally_safe:
        return False
    allowed_tokens = {str(value) for value in config.get("format_protected_token_types", [])}
    if span.token_type in allowed_tokens:
        return True
    return bool(
        table_profile
        and table_profile.get("format_protected_text", False)
        and paragraph.context.container_type == "table_cell"
    )


def _table_profile_covers_policy(paragraph: Any, properties: dict[str, Any], table_profile: dict[str, Any] | None) -> bool:
    if not properties or not table_profile or paragraph.context.container_type != "table_cell":
        return False
    covered: dict[str, Any] = {}
    for slot, value in dict(table_profile.get("fonts") or {}).items():
        if slot in {"ascii", "hAnsi", "eastAsia", "cs"} and value:
            covered[f"font.{slot}"] = value
    covered["font.size_pt"] = table_profile.get("font_size_pt")
    for slot, value in dict(table_profile.get("languages") or {}).items():
        if slot in {"val", "eastAsia", "bidi"} and value:
            covered[f"lang.{slot}"] = value
    section = "header" if paragraph.context.semantic_role == "table.header" else "body"
    section_values = dict(table_profile.get(section) or {})
    if "bold" in section_values:
        covered["font.bold"] = bool(section_values["bold"])
    return all(key in covered and _equivalent_policy_value(covered[key], value) for key, value in properties.items())


def _equivalent_policy_value(left: Any, right: Any) -> bool:
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return float(left) == float(right)
    return left == right


def _deletion_sort_key(item: dict[str, Any]) -> tuple[int, int, int, int]:
    value = dict(item.get("value") or {})
    address = dict(value.get("table_address") or {})
    return (
        -int(value.get("body_order", -1)),
        -int(address.get("row", -1)),
        -int(address.get("column", -1)),
        -int(address.get("paragraph", -1)),
    )
