from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from document_engine.contracts.source_reference import source_id_of
from document_engine.input.package_inventory import inspect_docx_package

from .context import RefinementContext
from .contracts import ExpectedEffects, FeatureFindings, FeaturePlan, RefinementIntent, ReviewItem, TextSpan
from .native_inventory import build_native_word_inventory
from .plugin import RefinementPlugin


_CAPTION = re.compile(r"^\s*(?P<label>图|表|公式|Figure|Table|Equation)\s*[（(]?(?P<number>[A-Za-z]?\d+(?:[-.．]\d+)*)[）)]?", re.IGNORECASE)
_HEADING_NUMBER = re.compile(r"^\s*(?:第\s*)?(?P<number>[A-Za-z]?\d+(?:[.．-]\d+)*|[A-Z])(?:\s*章)?[\s、.．]?")
_REFERENCE_PATTERNS = (
    re.compile(r"(?P<prefix>如?图\s*)[（(]?(?P<number>[A-Za-z]?\d+(?:[-.．]\d+)*)[）)]?"),
    re.compile(r"(?P<prefix>(?:见|参见)?表\s*)[（(]?(?P<number>[A-Za-z]?\d+(?:[-.．]\d+)*)[）)]?"),
    re.compile(r"(?P<prefix>(?:由)?式\s*[（(])(?P<number>[A-Za-z]?\d+(?:[-.．]\d+)*)(?=[）)])"),
    re.compile(r"(?P<prefix>(?:参见|详见)?第?\s*)(?P<number>\d+(?:[.．]\d+)+)(?=\s*节)"),
    re.compile(r"(?P<prefix>(?:参见|详见)?附录\s*)(?P<number>[A-Z])\b"),
    re.compile(r"(?P<prefix>Figure\s+)(?P<number>\d+(?:[-.]\d+)*)", re.IGNORECASE),
    re.compile(r"(?P<prefix>Table\s+)(?P<number>\d+(?:[-.]\d+)*)", re.IGNORECASE),
    re.compile(r"(?P<prefix>Equation\s*[（(]?)(?P<number>\d+(?:[-.]\d+)*)", re.IGNORECASE),
)
_PAGE_REFERENCE_PATTERNS = (
    re.compile(
        r"(?:如?图|(?:见|参见)?表|(?:由)?式\s*[（(]?)\s*"
        r"[（(]?(?P<number>[A-Za-z]?\d+(?:[-.．]\d+)*)[）)]?"
        r"\s*(?:所示)?\s*(?:[，,;；]\s*)?(?:见|位于)?第?\s*(?P<page>\d+)(?=\s*页)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:Figure|Table|Equation)\s+(?P<number>\d+(?:[-.]\d+)*)"
        r"\s*(?:,|;)?\s*(?:on|at)\s+page\s+(?P<page>\d+)\b",
        re.IGNORECASE,
    ),
)
_AUTO_FIX = re.compile(r" {2,}|\t{2,}|[\x00-\x08\x0b\x0c\x0e-\x1f]")


class BasePlugin:
    name = "base"
    depends_on: tuple[str, ...] = ()
    capabilities: frozenset[str] = frozenset()

    def validate(self, context: RefinementContext, plan: FeaturePlan) -> list[ReviewItem]:
        return []

    def _review(
        self,
        code: str,
        message: str,
        *,
        source_ids: Iterable[str] = (),
        object_id: str = "",
        severity: str = "review",
        blocking: bool = False,
        details: dict[str, Any] | None = None,
    ) -> ReviewItem:
        return ReviewItem(
            review_id="",
            code=code,
            severity=severity,
            message=message,
            plugin=self.name,
            source_ids=list(source_ids),
            target_object_id=object_id,
            rule_id=f"{self.name}.{code}.v1",
            blocking=blocking,
            details=details or {},
        )

    def _intent(
        self,
        *,
        action: str,
        domain: str,
        object_id: str,
        source_ids: Iterable[str],
        anchor: str = "inside",
        span: TextSpan | None = None,
        depends_on: Iterable[str] = (),
        effects: ExpectedEffects | None = None,
        risk: str = "low",
        confidence: float = 1.0,
        reason: str,
        value: Any = None,
        handler: str = "",
        target_node_id: str = "",
        preconditions: dict[str, Any] | None = None,
        rollback_group: str = "",
    ) -> RefinementIntent:
        source_values = list(source_ids)
        key_basis = f"{self.name}|{action}|{object_id}|{'|'.join(source_values)}|{span.start if span else ''}|{span.end if span else ''}"
        return RefinementIntent(
            intent_id="",
            plugin=self.name,
            action=action,
            domain=domain,
            target_object_id=object_id,
            source_ids=source_values,
            anchor=anchor,
            text_span=span,
            depends_on=list(depends_on),
            preconditions=preconditions or {},
            expected_effects=effects or ExpectedEffects(),
            risk=risk,
            on_failure="rollback_group" if context_strict(self) else "review",
            idempotency_key=key_basis,
            rollback_group=rollback_group or f"rg:{self.name}:{object_id or (source_values[0] if source_values else 'document')}",
            rule_id=f"{self.name}.{action}.v1",
            confidence=confidence,
            reason=reason,
            value=value,
            handler=handler or action,
            target_node_id=target_node_id,
        )


def context_strict(plugin: BasePlugin) -> bool:
    # on_failure is normalized by the orchestrator from the actual context;
    # the conservative default keeps standalone plugin plans transactional.
    return True


class ObjectIdentityPlugin(BasePlugin):
    name = "object_identity"
    capabilities = frozenset({"bookmark.write", "object.identity"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        caption_owned_nodes = {
            str(node.metadata.get("target_node_id", ""))
            for node in context.document_tree.nodes.values()
            if _caption_will_own_bookmark(context, node)
        }
        facts = [
            {**item.to_dict(), "caption_owned": item.tree_node_id in caption_owned_nodes}
            for item in context.object_registry.objects.values()
        ]
        return FeatureFindings(self.name, facts=facts, metrics={"object_count": len(facts)})

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, required_capabilities=set(self.capabilities))
        existing = {item.name for item in context.inventory.bookmarks if not item.broken}
        for fact in findings.facts:
            if fact.get("caption_owned"):
                continue
            if fact["bookmark_name"] in existing:
                continue
            plan.intents.append(self._intent(
                action="bookmark.add",
                domain="bookmark",
                object_id=fact["object_id"],
                source_ids=[fact["source_id"]],
                effects=ExpectedEffects(bookmark_delta=1, enforcement="exact"),
                reason="Create a stable, reusable navigation target for a semantic object.",
                value={"name": fact["bookmark_name"], "bookmark_id": fact.get("bookmark_id")},
                target_node_id=fact["tree_node_id"],
                preconditions={"expected_object_type": fact["object_type"]},
            ))
        return plan


class HeadingNumberingPlugin(BasePlugin):
    name = "heading_numbering"
    depends_on = ("object_identity",)
    capabilities = frozenset({"numbering.multilevel", "paragraph.pagination", "run_span.replace"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        facts, reviews = [], []
        headings = sorted(
            (
                node for node in context.document_tree.nodes.values()
                if node.node_type == "heading" and node.source_refs
                and not node.semantic_role.startswith("appendix")
                and not re.match(r"^\s*附录(?:\s|[A-Z])", node.text)
            ),
            key=lambda node: _source_order(source_id_of(node.source_refs[0])),
        )
        counters = [0] * 9
        policy = str(context.config.heading_numbering.get("remove_manual_numbering", "safe_only"))
        for node in headings:
            source_id = source_id_of(node.source_refs[0]) if node.source_refs else ""
            level = max(1, min(9, int(node.metadata.get("level", 1))))
            counters[level - 1] += 1
            for index in range(level, len(counters)):
                counters[index] = 0
            expected_number = ".".join(str(value) for value in counters[:level])
            match = _HEADING_NUMBER.match(node.text)
            paragraph_map = context.paragraph_map(source_id)
            span = TextSpan(match.start(), match.end()) if match else None
            risks = sorted({
                flag for run in paragraph_map.slices_for(span) for flag in run.risk_flags
            }) if paragraph_map and span else []
            manual_number = _number(match.group("number")) if match else ""
            upgrade_manual = bool(
                match and policy == "safe_only" and not risks and manual_number == expected_number
            )
            facts.append({
                "node_id": node.node_id,
                "source_id": source_id,
                "object_id": context.object_registry.by_node.get(node.node_id, ""),
                "level": level,
                "has_manual_number": bool(match and match.group(0).strip()),
                "upgrade_manual": upgrade_manual,
                "manual_prefix": match.group(0) if match else "",
                "expected_number": expected_number,
                "text_span": [match.start(), match.end()] if match else None,
            })
            if match and not upgrade_manual:
                reviews.append(self._review(
                    "manual_heading_number_preserved",
                    "The heading contains a manual number that could not be proven equivalent to the native numbering plan.",
                    source_ids=[source_id],
                    object_id=context.object_registry.by_node.get(node.node_id, ""),
                    blocking=bool(context.config.strict),
                    details={
                        "manual_number": manual_number, "expected_number": expected_number,
                        "policy": policy, "risk_flags": risks,
                    },
                ))
        migration_blocked = any(fact["has_manual_number"] and not fact["upgrade_manual"] for fact in facts)
        if migration_blocked:
            for fact in facts:
                fact["allow_native_numbering"] = False
                if fact["upgrade_manual"]:
                    fact["upgrade_manual"] = False
                    reviews.append(self._review(
                        "manual_heading_migration_sequence_blocked",
                        "A proven manual prefix was preserved because another heading prevents an all-document numbering migration.",
                        source_ids=[fact["source_id"]], object_id=fact["object_id"],
                    ))
        else:
            for fact in facts:
                fact["allow_native_numbering"] = True
        return FeatureFindings(self.name, facts=facts, review_items=reviews)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, review_items=list(findings.review_items), required_capabilities=set(self.capabilities))
        for fact in findings.facts:
            if not fact.get("allow_native_numbering", True):
                continue
            if fact["has_manual_number"] and not fact["upgrade_manual"]:
                continue
            plan.intents.append(self._intent(
                action="numbering.apply_heading",
                domain="numbering",
                object_id=fact["object_id"],
                source_ids=[fact["source_id"]],
                span=TextSpan(*fact["text_span"]) if fact.get("upgrade_manual") and fact.get("text_span") else None,
                effects=ExpectedEffects(
                    numbering_changes=[f"heading.level_{fact['level']}"],
                    literal_business_text_change_allowed=bool(fact.get("upgrade_manual")),
                    generated_text_classification="manual_heading_number_to_native" if fact.get("upgrade_manual") else "",
                    enforcement="exact",
                ),
                reason="Bind a semantic heading to the native multilevel list definition.",
                value={
                    "level": fact["level"],
                    "scheme": context.config.heading_numbering.get("scheme", "chapter_decimal"),
                    "appendix_scheme": context.config.heading_numbering.get("appendix_scheme", "alpha_decimal"),
                    "fallback": context.config.heading_numbering.get("fallback", {}),
                    "manual_prefix_span": fact["text_span"] if fact.get("upgrade_manual") else None,
                    "manual_prefix": fact["manual_prefix"] if fact.get("upgrade_manual") else "",
                    "expected_number": fact["expected_number"],
                },
                target_node_id=fact["node_id"],
                preconditions={"expected_text": fact["manual_prefix"]} if fact.get("upgrade_manual") else {},
            ))
        return plan


class CaptionPlugin(BasePlugin):
    name = "caption"
    depends_on = ("object_identity", "heading_numbering")
    capabilities = frozenset({"field.seq", "field.ref", "run_span.replace"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        if not bool(context.config.caption.get("upgrade_manual", True)):
            return FeatureFindings(self.name, metrics={"upgrade_manual": False})
        facts, reviews = [], []
        chapter_profiles = [
            name for name, profile in context.config.caption.get("profiles", {}).items()
            if isinstance(profile, dict) and str(profile.get("mode", "chapter")) == "chapter"
        ]
        if chapter_profiles:
            level_one = [
                node for node in context.document_tree.nodes.values()
                if node.node_type == "heading" and int(node.metadata.get("level", 1)) == 1 and node.source_refs
            ]
            native_level_one = any(
                (context.raw_for_source(source_id_of(node.source_refs[0])) is not None)
                and context.raw_for_source(source_id_of(node.source_refs[0])).layout_features.get("numbering_level") == 0
                for node in level_one
            )
            safely_migratable = bool(level_one and context.config.plugin_enabled("heading_numbering"))
            if not native_level_one and not safely_migratable:
                reviews.append(self._review(
                    "caption_chapter_numbering_unavailable",
                    "Chapter-mode captions require a native or safely migratable Heading 1 sequence.",
                    blocking=bool(context.config.strict),
                    details={"profiles": chapter_profiles, "heading_level_1_count": len(level_one)},
                ))
        for node in context.document_tree.nodes.values():
            if node.node_type != "caption":
                continue
            source_id = source_id_of(node.source_refs[0]) if node.source_refs else ""
            raw = context.raw_for_source(source_id)
            match = _CAPTION.match(node.text)
            target = context.object_registry.for_node(str(node.metadata.get("target_node_id", "")))
            if raw and raw.content_features.get("has_field"):
                continue
            if match is None or target is None:
                review = _policy_review(
                    self, str(context.config.caption.get("unresolved_action", "review")),
                    "caption_unresolved",
                    "Caption numbering was left unchanged because its number span or target was not unique.",
                    source_ids=[source_id], object_id=target.object_id if target else "",
                )
                if review is not None:
                    reviews.append(review)
                continue
            start, end = match.span("number")
            paragraph_map = context.paragraph_map(source_id)
            risks = sorted({flag for run in paragraph_map.slices_for(TextSpan(start, end)) for flag in run.risk_flags}) if paragraph_map else []
            if risks:
                reviews.append(self._review(
                    "caption_span_high_risk",
                    "Caption number overlaps protected Word structures and was preserved.",
                    source_ids=[source_id],
                    object_id=target.object_id,
                    details={"risk_flags": risks},
                ))
                continue
            caption_type = str(node.metadata.get("caption_type", "figure"))
            if match.group("label").lower() == "equation" or match.group("label") == "公式":
                caption_type = "formula"
            if caption_type == "formula" and context.config.formula.get("numbering", "chapter") == "preserve":
                continue
            profile = dict(context.config.caption.get("profiles", {}).get(caption_type, {}))
            configured_label = str(profile.get("label", match.group("label")))
            label_start, label_end = match.span("label")
            label_risks = sorted({
                flag for run in paragraph_map.slices_for(TextSpan(label_start, label_end)) for flag in run.risk_flags
            }) if paragraph_map else []
            rewrite_label = bool(context.config.caption.get("rewrite_label", False))
            label_mismatch = configured_label.casefold() != match.group("label").casefold()
            if label_mismatch and (not rewrite_label or label_risks):
                reviews.append(self._review(
                    "caption_label_mismatch_preserved",
                    "The caption label differs from the configured profile and was preserved.",
                    source_ids=[source_id], object_id=target.object_id,
                    details={
                        "actual_label": match.group("label"), "configured_label": configured_label,
                        "rewrite_enabled": rewrite_label, "risk_flags": label_risks,
                    },
                ))
            desired_position = str(profile.get("position", "below" if caption_type == "figure" else "above"))
            source_order = _source_order(source_id)
            target_order = _source_order(target.source_id)
            position_mismatch = source_order >= 0 and target_order >= 0 and (
                (desired_position == "above" and source_order >= target_order)
                or (desired_position == "below" and source_order <= target_order)
            )
            if position_mismatch:
                reviews.append(self._review(
                    "caption_position_mismatch",
                    "Caption numbering can be upgraded, but block reordering was preserved for review.",
                    source_ids=[source_id, target.source_id], object_id=target.object_id,
                    details={"caption_type": caption_type, "configured_position": desired_position},
                ))
            facts.append({
                "node_id": node.node_id,
                "source_id": source_id,
                "target_object_id": target.object_id,
                "bookmark_name": target.bookmark_name,
                "caption_type": caption_type,
                "configured_position": desired_position,
                "label_replacement": configured_label if label_mismatch and rewrite_label and not label_risks else "",
                "label_start": label_start,
                "label_end": label_end,
                "original_label": match.group("label"),
                "start": start,
                "end": end,
                "cached_result": match.group("number"),
            })
        return FeatureFindings(self.name, facts=facts, review_items=reviews)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, review_items=list(findings.review_items), required_capabilities=set(self.capabilities))
        grouped: dict[str, list[dict[str, Any]]] = {}
        for fact in findings.facts:
            grouped.setdefault(str(fact["target_object_id"]), []).append(fact)
        for object_id, group in sorted(grouped.items()):
            group.sort(key=lambda item: _source_order(str(item["source_id"])))
            numbers = {_number(str(item["cached_result"])) for item in group}
            caption_types = {str(item["caption_type"]) for item in group}
            if len(caption_types) != 1:
                plan.review_items.append(self._review(
                    "caption_group_inconsistent",
                    "Captions bound to one object disagree on object type.",
                    source_ids=[str(item["source_id"]) for item in group],
                    object_id=object_id,
                    blocking=bool(context.config.strict),
                    details={"numbers": sorted(numbers), "caption_types": sorted(caption_types)},
                ))
                continue
            primary_cached_result = str(group[0]["cached_result"])
            if len(numbers) != 1:
                plan.review_items.append(self._review(
                    "caption_manual_number_converged",
                    "Conflicting manual numbers in one multilingual caption group will converge on the primary caption's native field.",
                    source_ids=[str(item["source_id"]) for item in group],
                    object_id=object_id,
                    blocking=False,
                    details={
                        "primary_number": _number(primary_cached_result),
                        "original_numbers": sorted(numbers),
                    },
                ))
            for index, fact in enumerate(group):
                fact["number_owner"] = index == 0
                fact["caption_group_size"] = len(group)
                fact["caption_group_index"] = index
                fact["primary_cached_result"] = primary_cached_result
        for fact in [item for group in grouped.values() for item in group if "number_owner" in item]:
            profiles = dict(context.config.caption.get("profiles", {}))
            profile = dict(profiles.get(fact["caption_type"], {}))
            sequence = str(profile.get("sequence") or {"figure": "Figure", "table": "Table", "formula": "Equation"}.get(fact["caption_type"], fact["caption_type"].title()))
            components = _caption_field_components(profile, sequence, fact["cached_result"]) if fact["number_owner"] else []
            field_delta: dict[str, int] = {}
            for component in components:
                if component.get("instruction"):
                    field_type = str(component["instruction"]).split(" ", 1)[0].upper()
                    field_delta[field_type] = field_delta.get(field_type, 0) + 1
            if not fact["number_owner"]:
                field_delta = {"REF": 1}
            plan.intents.append(self._intent(
                action="field.create_seq" if fact["number_owner"] else "field.create_ref",
                domain="field",
                object_id=fact["target_object_id"],
                source_ids=[fact["source_id"]],
                anchor="replace_span",
                span=TextSpan(fact["start"], fact["end"]),
                effects=ExpectedEffects(
                    field_delta=field_delta,
                    bookmark_delta=1 if fact["number_owner"] else 0,
                    visible_field_result_change_allowed=True,
                    generated_text_classification="field_result",
                    enforcement="exact",
                ),
                reason=(
                    "Upgrade the primary caption number to the object's single native SEQ field."
                    if fact["number_owner"]
                    else "Link the secondary-language caption number to the primary caption bookmark with REF."
                ),
                value={
                    "components": components,
                    "instruction": f"REF {fact['bookmark_name']} \\h",
                    "cached_result": fact["cached_result"] if fact["number_owner"] else fact["primary_cached_result"],
                    "sequence": sequence,
                    "bookmark_name": fact["bookmark_name"],
                    "profile": profile,
                },
                target_node_id=fact["node_id"],
                preconditions={"bookmark_name": fact["bookmark_name"], "expected_text": fact["cached_result"]},
                rollback_group=f"rg:caption:{fact['target_object_id']}",
            ))
            if fact.get("label_replacement"):
                plan.intents.append(self._intent(
                    action="text.replace_span",
                    domain="typography",
                    object_id=fact["target_object_id"],
                    source_ids=[fact["source_id"]],
                    anchor="replace_span",
                    span=TextSpan(fact["label_start"], fact["label_end"]),
                    effects=ExpectedEffects(
                        literal_business_text_change_allowed=True,
                        generated_text_classification="configured_caption_label",
                        enforcement="exact",
                    ),
                    reason="Replace the caption label only because the explicit profile enabled label rewriting.",
                    value={"text": fact["label_replacement"], "expected_text": fact["original_label"]},
                    target_node_id=fact["node_id"],
                    preconditions={"expected_text": fact["original_label"]},
                ))
        return plan


class CrossReferencePlugin(BasePlugin):
    name = "cross_reference"
    depends_on = ("caption", "object_identity")
    capabilities = frozenset({"field.ref", "field.pageref", "run_span.replace"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        if not bool(context.config.cross_reference.get("replace_manual_number", True)):
            return FeatureFindings(self.name, metrics={"replace_manual_number": False})
        target_index: dict[tuple[str, str], list[Any]] = {}
        for node in context.document_tree.nodes.values():
            if node.node_type == "caption":
                match = _CAPTION.match(node.text)
                target = context.object_registry.for_node(str(node.metadata.get("target_node_id", "")))
                bookmark_ready = bool(target and any(
                    item.name == target.bookmark_name and not item.broken
                    for item in context.inventory.bookmarks
                ))
                if match and target and (_caption_will_own_bookmark(context, node) or bookmark_ready):
                    kind = _reference_kind(match.group("label"))
                    _append_unique_target(target_index, (kind, _number(match.group("number"))), target)
            elif node.node_type == "heading":
                match = _HEADING_NUMBER.match(node.text)
                target = context.object_registry.for_node(node.node_id)
                if match and target:
                    value = _number(match.group("number"))
                    _append_unique_target(target_index, ("heading", value), target)
                    if value.isalpha():
                        _append_unique_target(target_index, ("appendix", value), target)
        facts, reviews = [], []
        for node in context.document_tree.nodes.values():
            if node.node_type not in {"paragraph", "references", "reference", "reference_normal"}:
                continue
            source_id = source_id_of(node.source_refs[0]) if node.source_refs else ""
            paragraph_map = context.paragraph_map(source_id)
            for pattern in _REFERENCE_PATTERNS:
                for match in pattern.finditer(node.text):
                    kind = _pattern_kind(match.group("prefix"))
                    candidates = target_index.get((kind, _number(match.group("number"))), [])
                    if len(candidates) != 1:
                        review = _policy_review(
                            self, str(context.config.cross_reference.get("unresolved_action", "review")),
                            "reference_target_not_unique",
                            "Manual reference was preserved because its target did not resolve uniquely.",
                            source_ids=[source_id],
                            details={"kind": kind, "identifier": match.group("number"), "candidate_count": len(candidates)},
                        )
                        if review is not None:
                            reviews.append(review)
                        continue
                    start, end = match.span("number")
                    span = TextSpan(start, end)
                    risks = sorted({flag for run in paragraph_map.slices_for(span) for flag in run.risk_flags}) if paragraph_map else []
                    if risks:
                        reviews.append(self._review(
                            "reference_span_high_risk",
                            "Manual reference overlaps protected Word structures and was preserved.",
                            source_ids=[source_id],
                            object_id=candidates[0].object_id,
                            details={"risk_flags": risks},
                        ))
                        continue
                    facts.append({
                        "node_id": node.node_id,
                        "source_id": source_id,
                        "target_object_id": candidates[0].object_id,
                        "bookmark_name": candidates[0].bookmark_name,
                        "kind": kind,
                        "start": start,
                        "end": end,
                        "cached_result": match.group("number"),
                    })
            if context.config.cross_reference.get("enable_pageref", True):
                for pattern in _PAGE_REFERENCE_PATTERNS:
                    for match in pattern.finditer(node.text):
                        prefix = match.group(0)[: match.start("number") - match.start()]
                        kind = _pattern_kind(prefix)
                        candidates = target_index.get((kind, _number(match.group("number"))), [])
                        if len(candidates) != 1:
                            continue
                        start, end = match.span("page")
                        span = TextSpan(start, end)
                        risks = sorted({flag for run in paragraph_map.slices_for(span) for flag in run.risk_flags}) if paragraph_map else []
                        if risks:
                            reviews.append(self._review(
                                "pageref_span_high_risk",
                                "Manual page reference overlaps protected Word structures and was preserved.",
                                source_ids=[source_id], object_id=candidates[0].object_id,
                                details={"risk_flags": risks},
                            ))
                            continue
                        facts.append({
                            "node_id": node.node_id,
                            "source_id": source_id,
                            "target_object_id": candidates[0].object_id,
                            "bookmark_name": candidates[0].bookmark_name,
                            "kind": kind,
                            "field_type": "PAGEREF",
                            "start": start,
                            "end": end,
                            "cached_result": match.group("page"),
                        })
        return FeatureFindings(self.name, facts=facts, review_items=reviews)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, review_items=list(findings.review_items), required_capabilities=set(self.capabilities))
        for fact in findings.facts:
            switches = " \\h" if context.config.cross_reference.get("hyperlink", True) else ""
            field_type = str(fact.get("field_type", "REF"))
            if field_type == "REF" and fact["kind"] in {"heading", "appendix"}:
                switches += " \\n"
            plan.intents.append(self._intent(
                action="field.create_pageref" if field_type == "PAGEREF" else "field.create_ref",
                domain="field",
                object_id=fact["target_object_id"],
                source_ids=[fact["source_id"]],
                anchor="replace_span",
                span=TextSpan(fact["start"], fact["end"]),
                effects=ExpectedEffects(field_delta={field_type: 1}, visible_field_result_change_allowed=True, generated_text_classification="field_result", enforcement="exact"),
                reason=f"Replace only the uniquely resolved manual reference number with {field_type}.",
                value={
                    "instruction": f"{field_type} {fact['bookmark_name']}{switches}",
                    "cached_result": fact["cached_result"],
                    "bookmark_name": fact["bookmark_name"],
                },
                target_node_id=fact["node_id"],
                preconditions={"expected_text": fact["cached_result"]},
            ))
        return plan


class TocPlugin(BasePlugin):
    name = "toc"
    depends_on = ("heading_numbering", "cross_reference", "front_matter")
    capabilities = frozenset({"field.toc", "paragraph.insert", "style.semantic", "paragraph.pagination"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        existing = [item for item in context.inventory.fields if item.field_type == "TOC" and not item.broken]
        broken = [item for item in context.inventory.fields if item.field_type == "TOC" and item.broken]
        facts: list[dict[str, Any]] = [{"existing": True, "field_id": item.field_id} for item in existing]
        reviews: list[ReviewItem] = []
        if broken:
            reviews.append(self._review("toc_broken", "An existing TOC field is structurally broken and was not replaced automatically.", blocking=context.config.strict))
        if not existing and not broken and context.config.toc.get("insert_if_missing", True):
            candidates = []
            configured = str(context.config.toc.get("insertion_anchor", "auto"))
            create_heading = configured == "body_start"
            if create_heading:
                candidates = _body_start_candidates(
                    context, str(context.config.section.get("body_start_anchor", "auto")),
                )
            else:
                for node in context.document_tree.nodes.values():
                    source_id = source_id_of(node.source_refs[0]) if node.source_refs else ""
                    if configured not in {"", "auto"} and source_id == configured:
                        candidates.append(node)
                    elif configured in {"", "auto"} and node.text.strip() in {"目录", "目 录", "Contents", "Table of Contents"}:
                        candidates.append(node)
            if len(candidates) == 1:
                node = candidates[0]
                facts.append({
                    "existing": False, "node_id": node.node_id,
                    "source_id": source_id_of(node.source_refs[0]),
                    "create_heading": create_heading,
                })
            else:
                reviews.append(self._review(
                    "toc_anchor_not_unique",
                    "TOC insertion was skipped because no unique, policy-approved insertion anchor exists.",
                    blocking=bool(context.config.strict and create_heading),
                    details={"candidate_count": len(candidates), "configured_anchor": configured},
                ))
        return FeatureFindings(self.name, facts=facts, review_items=reviews)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        levels = context.config.toc.get("levels", [1, 3])
        style_roles = dict(context.config.toc.get("level_style_roles", {}))
        required_styles = ({
            str(style_roles.get(str(level), f"toc.level_{level}"))
            for level in range(int(levels[0]), int(levels[1]) + 1)
        } if findings.facts else set())
        heading_style = str(context.config.toc.get("heading_style_role", "toc.heading"))
        if heading_style and any(not fact.get("existing", False) for fact in findings.facts):
            required_styles.add(heading_style)
        plan = FeaturePlan(
            self.name, review_items=list(findings.review_items), required_capabilities=set(self.capabilities),
            generated_artifacts={"toc"}, required_semantic_roles=required_styles,
        )
        for fact in findings.facts:
            if fact["existing"]:
                continue
            if heading_style and not fact.get("create_heading", False):
                plan.intents.append(self._intent(
                    action="paragraph.format_semantic",
                    domain="paragraph",
                    object_id=f"toc-heading:{fact['source_id']}",
                    source_ids=[fact["source_id"]],
                    effects=ExpectedEffects(style_changes=[heading_style]),
                    reason="Apply the exact template-owned TOC heading style or its configured fallback.",
                    value={
                        "semantic_role": heading_style,
                        "keep_together": True,
                        "keep_with_next": True,
                        "page_break_before": bool(context.config.toc.get("page_break_before", True)),
                    },
                    target_node_id=fact["node_id"],
                ))
            switches = f'\\o "{int(levels[0])}-{int(levels[1])}"'
            if context.config.toc.get("hyperlinks", True):
                switches += " \\h \\z \\u"
            if not context.config.toc.get("show_page_numbers", True):
                switches += " \\n"
            plan.intents.append(self._intent(
                action="toc.insert",
                domain="toc",
                object_id="generated:toc",
                source_ids=[fact["source_id"]],
                anchor="before" if fact.get("create_heading", False) else "after",
                effects=ExpectedEffects(field_delta={"TOC": 1}, paragraph_delta=2 if fact.get("create_heading", False) else 1, visible_field_result_change_allowed=True, generated_text_classification="toc", enforcement="exact"),
                reason="Insert one native TOC at the uniquely identified front-matter anchor.",
                value={
                    "instruction": f"TOC {switches}", "cached_result": "右键更新目录",
                    "position": "before" if fact.get("create_heading", False) else "after",
                    "create_heading": bool(fact.get("create_heading", False)),
                    "heading_text": "目录", "semantic_role": heading_style,
                    "page_break_before": bool(context.config.toc.get("page_break_before", True)),
                },
                target_node_id=fact["node_id"],
            ))
        return plan


class SectionPlugin(BasePlugin):
    name = "section"
    depends_on = ("toc", "front_matter")
    capabilities = frozenset({"section.create", "section.restore", "page.numbering", "page.setup"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        facts, reviews = [], []
        page_setup = dict(context.config.section.get("page_setup", {}))
        if page_setup.get("enabled", False):
            facts.append({"kind": "page_setup", "config": page_setup})
        page_numbering = dict(context.config.section.get("page_numbering", {}))
        if page_numbering.get("enabled", False):
            configured_anchor = str(context.config.section.get("body_start_anchor", "auto"))
            candidates = _body_start_candidates(context, configured_anchor)
            cover = dict(page_numbering.get("cover", {}))
            cover_id = str(cover.get("component_id", ""))
            components = [
                item for item in context.config.front_matter.get("components", [])
                if isinstance(item, dict) and str(item.get("component_id", "")) == cover_id
                and str(item.get("section_role", "")) == "cover"
            ]
            if len(candidates) != 1:
                reviews.append(self._review(
                    "body_start_anchor_not_unique",
                    "Structured page numbering requires one exact body-start anchor.",
                    blocking=bool(context.config.strict),
                    details={"candidate_count": len(candidates), "configured_anchor": configured_anchor},
                ))
            elif len(components) != 1:
                reviews.append(self._review(
                    "cover_component_not_unique",
                    "Structured page numbering requires one configured cover component.",
                    blocking=True,
                    details={"candidate_count": len(components), "component_id": cover_id},
                ))
            else:
                boundary = candidates[0]
                facts.append({
                    "kind": "page_regions", "node_id": boundary.node_id,
                    "source_id": source_id_of(boundary.source_refs[0]),
                    "cover_component_id": cover_id,
                    "page_numbering": page_numbering,
                })
        elif context.config.section.get("front_matter_roman_pages", True) and int(context.inventory.counts.get("page_numbering", 0)) == 0:
            headings = [
                node
                for node in context.document_tree.nodes.values()
                if node.node_type == "heading" and int(node.metadata.get("level", 1)) == 1 and node.source_refs
            ]
            headings.sort(key=lambda node: source_id_of(node.source_refs[0]))
            configured_anchor = str(context.config.section.get("body_start_anchor", "auto"))
            explicit_boundary = next(
                (node for node in context.document_tree.nodes.values() if node.source_refs and source_id_of(node.source_refs[0]) == configured_anchor),
                None,
            ) if configured_anchor not in {"", "auto"} else None
            if explicit_boundary is not None or headings:
                boundary = explicit_boundary or headings[0]
                source_id = source_id_of(boundary.source_refs[0])
                match = re.fullmatch(r"src_(\d{6})", source_id)
                if match and int(match.group(1)) > 1:
                    facts.append({"kind": "page_numbering", "node_id": boundary.node_id, "source_id": source_id})
        for index, request in enumerate(context.config.section.get("breaks", [])):
            if not isinstance(request, dict):
                reviews.append(self._review("section_break_invalid", "A configured section break is not an object.", blocking=True))
                continue
            anchor = str(request.get("anchor", ""))
            node = next(
                (item for item in context.document_tree.nodes.values() if item.source_refs and source_id_of(item.source_refs[0]) == anchor),
                None,
            )
            if node is None:
                reviews.append(self._review(
                    "section_break_anchor_missing", "A configured section-break anchor does not exist.",
                    blocking=True, details={"index": index, "anchor": anchor},
                ))
                continue
            facts.append({
                "kind": "explicit_break", "node_id": node.node_id, "source_id": anchor,
                "request": dict(request),
            })
        for node in context.document_tree.nodes.values():
            if node.node_type != "table":
                continue
            source_id = source_id_of(node.source_refs[0]) if node.source_refs else ""
            raw = context.raw_for_source(source_id)
            if raw is None:
                continue
            columns = int(raw.content_features.get("column_count", 0))
            merged = list(raw.content_features.get("merged_cells", []))
            wide_policy = str(context.config.table.get("wide_table_policy", "preserve"))
            landscape_enabled = bool(context.config.section.get("wide_table_landscape", False))
            if columns >= 8 and not merged and wide_policy == "landscape_section" and landscape_enabled:
                facts.append({"kind": "wide_table", "node_id": node.node_id, "source_id": source_id, "columns": columns})
            elif columns >= 8 and not merged and wide_policy == "review":
                reviews.append(self._review(
                    "wide_table_review", "A wide table requires an explicit section-layout decision.",
                    source_ids=[source_id], details={"columns": columns},
                ))
            elif columns >= 8 and merged:
                reviews.append(self._review("wide_complex_table", "A wide table with merged cells requires a manual landscape-section decision.", source_ids=[source_id]))
        return FeatureFindings(self.name, facts=facts, review_items=reviews)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, review_items=list(findings.review_items), required_capabilities=set(self.capabilities))
        for fact in findings.facts:
            if fact.get("kind") == "page_setup":
                plan.intents.append(self._intent(
                    action="section.apply_page_setup",
                    domain="section",
                    object_id="document:page_setup",
                    source_ids=[],
                    effects=ExpectedEffects(),
                    reason="Apply explicitly configured page, margin, header/footer-distance, gutter, and column geometry.",
                    value=fact["config"],
                    target_node_id=context.document_tree.root_id,
                ))
                continue
            if fact.get("kind") == "explicit_break":
                request = fact["request"]
                plan.intents.append(self._intent(
                    action="section.insert_break",
                    domain="section",
                    object_id=f"section-break:{fact['source_id']}:{request.get('position', 'before')}",
                    source_ids=[fact["source_id"]],
                    anchor=str(request.get("position", "before")),
                    effects=ExpectedEffects(section_delta=1, paragraph_delta=1, enforcement="exact"),
                    risk="medium",
                    reason="Insert an explicitly anchored section boundary with isolated page-number policy.",
                    value=request,
                    target_node_id=fact["node_id"],
                ))
                continue
            if fact.get("kind") == "page_regions":
                page_numbering = dict(fact["page_numbering"])
                plan.intents.append(self._intent(
                    action="section.configure_regions",
                    domain="section",
                    object_id="document:page_numbering",
                    source_ids=[fact["source_id"]],
                    anchor="before",
                    effects=ExpectedEffects(
                        section_delta=2, paragraph_delta=0,
                        numbering_changes=["cover.hidden", "front.lower_roman", "body.decimal"],
                        enforcement="exact",
                    ),
                    risk="medium",
                    reason="Create deterministic cover, front-matter, and body sections with independent page numbering.",
                    value={
                        "cover_component_id": fact["cover_component_id"],
                        "cover": dict(page_numbering.get("cover", {})),
                        "front_matter": dict(page_numbering.get("front_matter", {})),
                        "body": dict(page_numbering.get("body", {})),
                        "break_type": str(context.config.section.get("body_section_break", "next_page")),
                    },
                    target_node_id=fact["node_id"],
                ))
                continue
            if fact.get("kind") == "page_numbering":
                plan.intents.append(self._intent(
                    action="section.configure_page_numbering",
                    domain="section",
                    object_id="document:page_numbering",
                    source_ids=[fact["source_id"]],
                    anchor="before",
                    effects=ExpectedEffects(section_delta=1, paragraph_delta=1, numbering_changes=["front.lower_roman", "body.decimal"], enforcement="exact"),
                    risk="medium",
                    reason="Create an explicit front-matter/body boundary with Roman and decimal page numbering.",
                    value={
                        "front_format": "lowerRoman", "front_start": 1,
                        "body_format": "decimal", "body_start": int(context.config.section.get("body_page_start", 1)),
                        "break_type": str(context.config.section.get("body_section_break", "next_page")),
                    },
                    target_node_id=fact["node_id"],
                ))
                continue
            if not context.config.section.get("wide_table_landscape", True):
                continue
            plan.intents.append(self._intent(
                action="section.wrap_landscape",
                domain="section",
                object_id=context.object_registry.by_node.get(fact["node_id"], ""),
                source_ids=[fact["source_id"]],
                effects=ExpectedEffects(section_delta=2, paragraph_delta=2, enforcement="exact"),
                risk="medium",
                reason="Wrap a proven simple wide table in landscape sections and restore portrait afterwards.",
                value={"restore_orientation": "portrait"},
                target_node_id=fact["node_id"],
            ))
        return plan


class TablePlugin(BasePlugin):
    name = "table"
    depends_on = ("section",)
    capabilities = frozenset({"table.layout", "table.header_repeat"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        facts, reviews = [], []
        for node in context.document_tree.nodes.values():
            if node.node_type != "table":
                continue
            source_id = source_id_of(node.source_refs[0]) if node.source_refs else ""
            raw = context.raw_for_source(source_id)
            if raw is None:
                continue
            merged = bool(raw.content_features.get("merged_cells"))
            nested = bool(raw.content_features.get("nested_table_count", 0))
            if merged or nested:
                reviews.append(self._review("complex_table_layout_preserved", "Complex table widths were preserved; only safe existing styling remains applicable.", source_ids=[source_id]))
                continue
            facts.append({"node_id": node.node_id, "source_id": source_id, "rows": int(raw.content_features.get("row_count", 0)), "columns": int(raw.content_features.get("column_count", 0))})
        return FeatureFindings(self.name, facts=facts, review_items=reviews)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, review_items=list(findings.review_items), required_capabilities=set(self.capabilities))
        for fact in findings.facts:
            plan.intents.append(self._intent(
                action="table.format",
                domain="table",
                object_id=context.object_registry.by_node.get(fact["node_id"], ""),
                source_ids=[fact["source_id"]],
                effects=ExpectedEffects(),
                reason="Apply measured-width, header-repeat, and row-splitting policy to a simple data table.",
                value={
                    "repeat_header": bool(context.config.table.get("repeat_header", True)),
                    "row_break_policy": str(context.config.table.get("row_break_policy", "auto")),
                    "long_row_character_threshold": int(context.config.table.get("long_row_character_threshold", 320)),
                    "width_policy": str(context.config.table.get("width_policy", "preserve")),
                },
                target_node_id=fact["node_id"],
            ))
        return plan


class ImagePlugin(BasePlugin):
    name = "image"
    depends_on = ("section",)
    capabilities = frozenset({"image.resize", "image.dpi.audit"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        facts, reviews = [], []
        minimum_dpi = int(context.config.image.get("min_effective_dpi", 150))
        low_dpi_action = str(context.config.image.get("low_dpi_action", "review"))
        for node in context.document_tree.nodes.values():
            if node.node_type != "figure":
                continue
            source_id = source_id_of(node.source_refs[0]) if node.source_refs else ""
            raw = context.raw_for_source(source_id)
            if raw is None:
                continue
            placements = {str(item.get("placement", "inline")) for item in raw.relationships}
            if "anchor" in placements:
                reviews.append(self._review("floating_image_preserved", "Floating image placement was preserved because wrapping semantics are not uniquely inferable.", source_ids=[source_id]))
                continue
            low_dpi = [item for item in raw.relationships if item.get("effective_dpi") is not None and float(item["effective_dpi"]) < minimum_dpi]
            if low_dpi and low_dpi_action != "ignore":
                reviews.append(self._review(
                    "image_low_effective_dpi",
                    "One or more images are below the configured effective-DPI threshold; media bytes were preserved.",
                    source_ids=[source_id],
                    severity="error" if low_dpi_action == "block" else "review",
                    blocking=low_dpi_action == "block",
                    details={"minimum_dpi": minimum_dpi, "images": [{"relationship_id": item.get("relationship_id"), "effective_dpi": item.get("effective_dpi")} for item in low_dpi]},
                ))
            facts.append({"node_id": node.node_id, "source_id": source_id, "image_count": len(raw.relationships), "minimum_dpi": minimum_dpi})
        return FeatureFindings(self.name, facts=facts, review_items=reviews)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, review_items=list(findings.review_items), required_capabilities=set(self.capabilities))
        for fact in findings.facts:
            plan.intents.append(self._intent(
                action="image.fit",
                domain="image",
                object_id=context.object_registry.by_node.get(fact["node_id"], ""),
                source_ids=[fact["source_id"]],
                effects=ExpectedEffects(media_invariant=True, relationship_invariant=True),
                reason="Fit inline images to the current text area without changing aspect ratio or media bytes.",
                value={
                    "max_width_inches": float(context.config.image.get("max_width_inches", 6.0)),
                    "preserve_aspect_ratio": bool(context.config.image.get("preserve_aspect_ratio", True)),
                    "preset": context.config.image.get("preset", "document"),
                    "alignment": context.config.image.get("alignment", "preserve"),
                    "space_before_pt": context.config.image.get("space_before_pt"),
                    "space_after_pt": context.config.image.get("space_after_pt"),
                    "keep_with_next": context.config.image.get("keep_with_next"),
                    "paragraph_height_policy": context.config.image.get("paragraph_height_policy", "release_exact_for_inline"),
                },
                target_node_id=fact["node_id"],
            ))
        return plan


class FormulaPlugin(BasePlugin):
    name = "formula"
    depends_on = ("caption", "section")
    capabilities = frozenset({"formula.layout", "field.seq", "field.visibility"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        facts, reviews = [], []
        formula_caption_targets = {
            str(node.metadata.get("target_node_id", ""))
            for node in context.document_tree.nodes.values()
            if node.node_type == "caption" and (
                str(node.metadata.get("caption_type", "")) == "formula"
                or bool(re.match(r"^\s*(?:公式|Equation)", node.text, re.IGNORECASE))
            )
        }
        numbering = str(context.config.formula.get("numbering", "chapter"))
        if context.config.formula.get("hide_legacy_mathtype_control_fields", True):
            for field in context.inventory.fields:
                instruction = " ".join(str(field.instruction).split())
                if (
                    not field.broken
                    and field.depth == 0
                    and field.part_name == "word/document.xml"
                    and field.field_type == "MACROBUTTON"
                    and re.match(r"^MACROBUTTON\s+MTEditEquationSection2\b", instruction, re.IGNORECASE)
                ):
                    if not field.source_id:
                        reviews.append(self._review(
                            "mathtype_control_owner_missing",
                            "A legacy MathType section-control field has no exact source owner.",
                            blocking=True,
                            details={"field_id": field.field_id},
                        ))
                        continue
                    owner = next(
                        (
                            node for node in context.document_tree.nodes.values()
                            if node.source_refs and source_id_of(node.source_refs[0]) == field.source_id
                        ),
                        None,
                    )
                    facts.append({
                        "kind": "legacy_mathtype_control",
                        "field_id": field.field_id,
                        "instruction": instruction,
                        "source_id": field.source_id,
                        "node_id": owner.node_id if owner is not None else context.document_tree.root_id,
                    })
        for node in context.document_tree.nodes.values():
            source_id = source_id_of(node.source_refs[0]) if node.source_refs else ""
            raw = context.raw_for_source(source_id)
            if node.node_type == "formula" or (raw and raw.content_features.get("has_formula")):
                facts.append({"node_id": node.node_id, "source_id": source_id})
                if numbering != "preserve" and (
                    node.node_id not in formula_caption_targets or not context.config.plugin_enabled("caption")
                ):
                    reviews.append(self._review(
                        "formula_caption_missing",
                        "Formula numbering is configured, but no upgradeable formula caption is bound to this formula.",
                        source_ids=[source_id], details={"numbering": numbering},
                    ))
        return FeatureFindings(self.name, facts=facts, review_items=reviews)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        style_role = str(context.config.formula.get("style_role", "formula.normal"))
        plan = FeaturePlan(
            self.name, review_items=list(findings.review_items), required_capabilities=set(self.capabilities),
            required_semantic_roles={style_role} if findings.facts else set(),
        )
        for fact in findings.facts:
            if fact.get("kind") == "legacy_mathtype_control":
                plan.intents.append(self._intent(
                    action="field.hide_legacy_control",
                    domain="field",
                    object_id=fact["field_id"],
                    source_ids=[fact["source_id"]],
                    effects=ExpectedEffects(
                        style_changes=["field.legacy_mathtype_control.hidden"],
                        enforcement="exact",
                    ),
                    reason=(
                        "Hide the presentation of a proven legacy MathType section-control field so native "
                        "TOC generation cannot collect its button label; preserve its instruction and nested fields."
                    ),
                    value={"field_id": fact["field_id"], "instruction": fact["instruction"]},
                    target_node_id=fact["node_id"],
                    preconditions={"required_capabilities": ["field.visibility"]},
                ))
                continue
            plan.intents.append(self._intent(
                action="formula.format",
                domain="formula",
                object_id=context.object_registry.by_node.get(fact["node_id"], ""),
                source_ids=[fact["source_id"]],
                effects=ExpectedEffects(style_changes=[style_role]),
                reason="Center native OMML formula content while preserving its editable representation.",
                value={
                    "semantic_role": style_role,
                    "alignment": context.config.formula.get("alignment", "center"),
                    "keep_together": bool(context.config.formula.get("keep_together", True)),
                },
                target_node_id=fact["node_id"],
            ))
        return plan


class TechnicalContentPlugin(BasePlugin):
    name = "technical_content"
    depends_on = ("paragraph_types", "formula")
    capabilities = frozenset({"style.semantic", "micro_typography.character_profile"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        facts = []
        code_enabled = bool(context.config.technical_content.get("code", {}).get("enabled", True))
        paragraph_plugin_enabled = context.config.plugin_enabled("paragraph_types")
        if code_enabled and not paragraph_plugin_enabled:
            for node in context.document_tree.nodes.values():
                if node.semantic_role in {"code", "paragraph.code"} and node.source_refs:
                    facts.append({
                        "kind": "code", "node_id": node.node_id,
                        "source_id": source_id_of(node.source_refs[0]),
                    })
        return FeatureFindings(self.name, facts=facts, metrics={
            "code_block_count": len(facts),
            "unit_policy_enabled": bool(context.config.technical_content.get("units", {}).get("enabled", True)),
            "symbol_policy_enabled": bool(context.config.technical_content.get("symbols", {}).get("enabled", True)),
        })

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        required = {"paragraph.code"} if findings.facts else set()
        plan = FeaturePlan(self.name, required_capabilities=set(self.capabilities), required_semantic_roles=required)
        for fact in findings.facts:
            plan.intents.append(self._intent(
                action="paragraph.format_semantic",
                domain="paragraph",
                object_id="",
                source_ids=[fact["source_id"]],
                effects=ExpectedEffects(style_changes=["paragraph.code"]),
                reason="Apply the configured code-block style without rewriting whitespace or technical text.",
                value={"semantic_role": "paragraph.code", "keep_together": True},
                target_node_id=fact["node_id"],
            ))
        return plan


class TypographyPlugin(BasePlugin):
    name = "typography"
    depends_on = ("table", "image", "formula", "cross_reference")
    capabilities = frozenset({"run_span.replace", "typography.safe_fix"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        # The phase-2 analyzer subsumes phase-1 whitespace auto-fixes with
        # grapheme/token/protection contracts. Running both would create two
        # writers for the same exact span.
        if context.config.plugin_enabled("micro_typography"):
            return FeatureFindings(self.name, metrics={"superseded_by": "micro_typography"})
        if not bool(context.config.typography.get("auto_fix", True)):
            return FeatureFindings(self.name, metrics={"auto_fix": False})
        facts, reviews = [], []
        for node in context.document_tree.nodes.values():
            if node.node_type not in {"paragraph", "references", "reference", "reference_normal", "heading", "caption", "document_title"}:
                continue
            source_id = source_id_of(node.source_refs[0]) if node.source_refs else ""
            raw = context.raw_for_source(source_id)
            paragraph_map = context.paragraph_map(source_id)
            excluded = bool(raw and raw.content_features.get("has_field")) or node.semantic_role in {"code", "formula.normal"}
            excluded |= "http://" in node.text or "https://" in node.text or "\\" in node.text
            if excluded or (paragraph_map and paragraph_map.risk_flags):
                continue
            matches = list(_AUTO_FIX.finditer(node.text))
            for match in reversed(matches):
                original = match.group(0)
                replacement = " " if original.isspace() else ""
                if paragraph_map:
                    risks = sorted({flag for run in paragraph_map.slices_for(TextSpan(match.start(), match.end())) for flag in run.risk_flags})
                    if risks:
                        reviews.append(self._review("typography_span_high_risk", "Unsafe typography span was preserved.", source_ids=[source_id], details={"risk_flags": risks}))
                        continue
                facts.append({"node_id": node.node_id, "source_id": source_id, "start": match.start(), "end": match.end(), "original": original, "replacement": replacement})
        return FeatureFindings(self.name, facts=facts, review_items=reviews)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, review_items=list(findings.review_items), required_capabilities=set(self.capabilities))
        for fact in findings.facts:
            plan.intents.append(self._intent(
                action="text.replace_span",
                domain="typography",
                object_id="",
                source_ids=[fact["source_id"]],
                anchor="replace_span",
                span=TextSpan(fact["start"], fact["end"]),
                effects=ExpectedEffects(literal_business_text_change_allowed=True, generated_text_classification="deterministic_normalization"),
                reason="Apply a deterministic auto-fix outside fields, URLs, code, formulas, and protected structures.",
                value={"text": fact["replacement"], "expected_text": fact["original"]},
                target_node_id=fact["node_id"],
                preconditions={"expected_text": fact["original"]},
            ))
        return plan


class FrontMatterPlugin(BasePlugin):
    name = "front_matter"
    depends_on = ("object_identity",)
    capabilities = frozenset({"metadata.core_properties"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        metadata = dict(context.config.front_matter.get("metadata", {}))
        sensitive = {key for key in metadata if key.lower() in {"classification", "security", "approval", "signature"}}
        reviews = []
        for key in sorted(sensitive):
            reviews.append(self._review("sensitive_metadata_review", f"Sensitive metadata field '{key}' requires an explicit template binding."))
            metadata.pop(key, None)
        facts = [{"kind": "metadata", "metadata": metadata}] if metadata else []
        for index, component in enumerate(context.config.front_matter.get("components", [])):
            if not isinstance(component, dict) or not component.get("source_docx"):
                reviews.append(self._review("component_config_invalid", "A front-matter component requires source_docx.", blocking=True, details={"index": index}))
                continue
            path = Path(str(component["source_docx"])).expanduser().resolve()
            if path.suffix.lower() != ".docx" or not path.is_file():
                reviews.append(self._review("component_source_missing", "A configured page component DOCX does not exist.", blocking=True, details={"index": index, "source_docx": str(path)}))
                continue
            position = str(component.get("position", "document_start"))
            anchor = str(component.get("anchor", ""))
            target = None
            if position != "document_start":
                target = next(
                    (node for node in context.document_tree.nodes.values() if node.source_refs and source_id_of(node.source_refs[0]) == anchor),
                    None,
                )
                if target is None:
                    reviews.append(self._review("component_anchor_missing", "A page component anchor does not exist.", blocking=True, details={"index": index, "anchor": anchor}))
                    continue
            package = inspect_docx_package(path)
            component_inventory = build_native_word_inventory(path)
            if component_inventory.protected_document or component_inventory.signed_document or component_inventory.macro_enabled:
                reviews.append(self._review(
                    "component_source_unsafe", "A protected, signed, or macro-enabled component cannot be imported.",
                    blocking=True, details={"index": index, "source_docx": str(path)},
                ))
                continue
            facts.append({
                "kind": "component", "index": index, "source_docx": str(path),
                "position": position, "anchor": anchor,
                "node_id": target.node_id if target else context.document_tree.root_id,
                "package": package, "inventory": component_inventory, "config": dict(component),
            })
        return FeatureFindings(self.name, facts=facts, review_items=reviews)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, review_items=list(findings.review_items), required_capabilities=set(self.capabilities))
        for fact in findings.facts:
            if fact.get("kind") == "component":
                package = fact["package"]
                component_inventory = fact["inventory"]
                plan.required_semantic_roles.update(
                    str(role) for role in fact["config"].get("required_style_roles", [])
                )
                relationship_count = int(package.get("image_relationship_count", 0)) + int(package.get("hyperlink_relationship_count", 0))
                embedded_section_count = max(0, int(package.get("section_count", 1)) - 1) if fact["config"].get("allow_sections", False) else 0
                field_delta: dict[str, int] = {}
                for field in component_inventory.fields:
                    field_delta[field.field_type] = field_delta.get(field.field_type, 0) + 1
                plan.required_capabilities.add("component.import")
                plan.intents.append(self._intent(
                    action="component.import",
                    domain="component",
                    object_id=f"component:{fact['index']}:{Path(fact['source_docx']).stem}",
                    source_ids=[fact["anchor"]] if fact["anchor"] else [],
                    anchor=fact["position"] if fact["position"] in {"before", "after"} else "inside",
                    effects=ExpectedEffects(
                        paragraph_delta=int(package.get("paragraph_count", 0)),
                        table_delta=int(package.get("table_count", 0)),
                        section_delta=embedded_section_count,
                        bookmark_delta=len(component_inventory.bookmarks) + 1,
                        field_delta=field_delta,
                        relationship_delta=relationship_count,
                        media_invariant=int(package.get("image_relationship_count", 0)) == 0,
                        relationship_changes=["component_import"],
                    ),
                    risk="medium",
                    reason="Import an explicitly configured reusable DOCX page component without rewriting its business text.",
                    value={
                        **fact["config"], "source_docx": fact["source_docx"],
                        "component_source_sha256": package.get("source_sha256", ""),
                    },
                    target_node_id=fact["node_id"],
                ))
                continue
            plan.intents.append(self._intent(
                action="metadata.set_core",
                domain="metadata",
                object_id="document",
                source_ids=[],
                effects=ExpectedEffects(),
                reason="Write explicitly configured, non-sensitive core document properties.",
                value=fact["metadata"],
            ))
        return plan


class HeaderFooterPlugin(BasePlugin):
    name = "header_footer"
    depends_on = ("section", "front_matter")
    capabilities = frozenset({"header_footer.link", "field.page"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        return FeatureFindings(self.name, metrics={
            "header_parts": sum(1 for item in context.inventory.parts if "/header" in item["part_name"]),
            "footer_parts": sum(1 for item in context.inventory.parts if "/footer" in item["part_name"]),
        })

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        # Existing template header/footer authority remains in the base compiler.
        # This plugin validates/declares capabilities and only writes when an
        # explicit page-number pattern is configured.
        plan = FeaturePlan(self.name, required_capabilities=set(self.capabilities))
        settings = dict(context.config.header_footer)
        legacy_pattern = settings.get("page_number_pattern")
        if legacy_pattern and not settings.get("patterns"):
            settings["patterns"] = {"footer": {"default": str(legacy_pattern)}}
        # The compiler imports template-owned header/footer package parts before
        # executing operations.  Keep an intent even when there is no explicit
        # content override so that relationship/media changes remain declared
        # and auditable instead of happening outside the plan.
        page_numbering = context.config.section.get("page_numbering", {})
        if bool(page_numbering.get("enabled", False)):
            field_types: dict[str, int] = {}
            for role in ("cover", "front_matter", "body"):
                role_settings = _header_footer_settings_for_role(settings, role)
                role_counts = _header_footer_token_counts(role_settings)
                if bool(role_settings.get("suppress_page_fields", False)):
                    role_counts = {
                        field_type: count
                        for field_type, count in role_counts.items()
                        if field_type not in {"PAGE", "NUMPAGES", "SECTIONPAGES"}
                    }
                for field_type, count in role_counts.items():
                    field_types[field_type] = field_types.get(field_type, 0) + count
        else:
            section_count = max(1, int(context.inventory.counts.get("sections", 1)))
            field_types = {
                field_type: count * section_count
                for field_type, count in _header_footer_token_counts(settings).items()
            }
        plan.intents.append(self._intent(
            action="header_footer.set_page_fields",
            domain="header_footer",
            object_id="document",
            source_ids=[],
            effects=ExpectedEffects(
                field_delta=field_types,
                visible_field_result_change_allowed=bool(field_types or settings.get("patterns")),
                generated_text_classification="header_footer",
                media_invariant=False,
                relationship_changes=["header_footer"],
            ),
            reason="Declare template header/footer authority and apply any explicit content or section-link policies after template import.",
            value=settings,
        ))
        return plan


class ListFormattingPlugin(BasePlugin):
    name = "list_formatting"
    depends_on = ("heading_numbering",)
    capabilities = frozenset({"numbering.list"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        facts = []
        for node in context.document_tree.nodes.values():
            if node.semantic_role in {"list", "list.item", "step", "clause"}:
                facts.append({"node_id": node.node_id, "source_id": source_id_of(node.source_refs[0]), "role": node.semantic_role})
        return FeatureFindings(self.name, facts=facts)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, required_capabilities=set(self.capabilities))
        for fact in findings.facts:
            plan.intents.append(self._intent(
                action="numbering.apply_list",
                domain="numbering",
                object_id="",
                source_ids=[fact["source_id"]],
                effects=ExpectedEffects(numbering_changes=[fact["role"]]),
                reason="Use native Word list numbering for a resolved list semantic role.",
                value={"role": fact["role"], "fallback": context.config.list_formatting.get("fallback", {})},
                target_node_id=fact["node_id"],
            ))
        return plan


class ParagraphTypesPlugin(BasePlugin):
    name = "paragraph_types"
    depends_on = ("list_formatting",)
    capabilities = frozenset({"paragraph.pagination", "style.semantic"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        facts = []
        for node in context.document_tree.nodes.values():
            if node.semantic_role in {"quote", "note", "warning", "conclusion", "recommendation", "example", "code"}:
                facts.append({"node_id": node.node_id, "source_id": source_id_of(node.source_refs[0]), "role": node.semantic_role})
        return FeatureFindings(self.name, facts=facts)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, required_capabilities=set(self.capabilities))
        for fact in findings.facts:
            role = f"paragraph.{fact['role']}"
            plan.required_semantic_roles.add(role)
            plan.intents.append(self._intent(
                action="paragraph.format_semantic",
                domain="paragraph",
                object_id="",
                source_ids=[fact["source_id"]],
                effects=ExpectedEffects(style_changes=[role]),
                reason="Apply the dedicated semantic paragraph style and pagination policy.",
                value={"semantic_role": role, "keep_together": fact["role"] in {"warning", "code"}},
                target_node_id=fact["node_id"],
            ))
        return plan


class FootnoteEndnotePlugin(BasePlugin):
    name = "footnote_endnote"
    depends_on = ("paragraph_types",)
    capabilities = frozenset({"notes.preserve", "notes.style"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        facts = [item for item in context.inventory.parts if item["part_name"] in {"word/footnotes.xml", "word/endnotes.xml"}]
        return FeatureFindings(self.name, facts=facts, metrics={"note_part_count": len(facts)})

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, required_capabilities=set(self.capabilities))
        for fact in findings.facts:
            part_name = str(fact["part_name"])
            role = "footnote.normal" if part_name == "word/footnotes.xml" else "endnote.normal"
            plan.required_semantic_roles.add(role)
            plan.intents.append(self._intent(
                action="notes.apply_style",
                domain="notes",
                object_id=part_name,
                source_ids=[],
                effects=ExpectedEffects(style_changes=[role]),
                reason="Apply the resolved template note style while preserving note identity and text.",
                value={"part_name": part_name, "semantic_role": role},
                target_node_id=context.document_tree.root_id,
            ))
        return plan


class AppendixPlugin(BasePlugin):
    name = "appendix"
    depends_on = ("heading_numbering", "section")
    capabilities = frozenset({"numbering.appendix", "paragraph.pagination"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        facts = []
        for node in context.document_tree.nodes.values():
            is_appendix_heading = (
                node.semantic_role == "appendix.heading"
                or (node.node_type == "heading" and node.semantic_role.startswith("appendix"))
                or bool(re.match(r"^\s*附录\s*[A-Z]", node.text))
            )
            if is_appendix_heading and node.source_refs:
                facts.append({"node_id": node.node_id, "source_id": source_id_of(node.source_refs[0]), "object_id": context.object_registry.by_node.get(node.node_id, ""), "level": int(node.metadata.get("level", 1))})
        return FeatureFindings(self.name, facts=facts)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        style_role = str(context.config.appendix.get("style_role", "appendix.heading"))
        plan = FeaturePlan(self.name, required_capabilities=set(self.capabilities), required_semantic_roles={style_role} if findings.facts else set())
        for fact in findings.facts:
            plan.intents.append(self._intent(
                action="appendix.format_heading",
                domain="appendix",
                object_id=fact["object_id"],
                source_ids=[fact["source_id"]],
                effects=ExpectedEffects(style_changes=[style_role], numbering_changes=["appendix.alpha_decimal"]),
                reason="Apply appendix pagination and independent alpha-decimal numbering.",
                value={
                    "semantic_role": style_role,
                    "page_break_before": bool(context.config.appendix.get("page_break_before", True)),
                    "include_in_toc": bool(context.config.appendix.get("include_in_toc", True)),
                    "level": fact["level"],
                    "scheme": context.config.heading_numbering.get("appendix_scheme", "alpha_decimal"),
                    "fallback_numbering": context.config.appendix.get("fallback_numbering", {}),
                },
                target_node_id=fact["node_id"],
            ))
        return plan


class BibliographyPlugin(BasePlugin):
    name = "bibliography"
    depends_on = ("appendix",)
    capabilities = frozenset({"bibliography.audit", "paragraph.hanging_indent"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        facts = []
        for node in context.document_tree.nodes.values():
            if node.semantic_role in {"bibliography.entry", "reference.entry"}:
                facts.append({"node_id": node.node_id, "source_id": source_id_of(node.source_refs[0])})
        return FeatureFindings(self.name, facts=facts)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        style_role = str(context.config.bibliography.get("style_role", "bibliography.entry"))
        plan = FeaturePlan(self.name, required_capabilities=set(self.capabilities), required_semantic_roles={style_role} if findings.facts else set())
        for fact in findings.facts:
            plan.intents.append(self._intent(
                action="bibliography.format_entry",
                domain="bibliography",
                object_id="",
                source_ids=[fact["source_id"]],
                effects=ExpectedEffects(style_changes=[style_role]),
                reason="Apply safe bibliography styling without reordering ambiguous fields.",
                value={
                    "semantic_role": style_role,
                    "hanging_indent_inches": float(context.config.bibliography.get("hanging_indent_inches", 0.25)),
                    "style": context.config.bibliography.get("style", "preserve"),
                },
                target_node_id=fact["node_id"],
            ))
        return plan


DEFAULT_PLUGIN_TYPES: tuple[type[RefinementPlugin], ...] = (
    ObjectIdentityPlugin,
    HeadingNumberingPlugin,
    CaptionPlugin,
    CrossReferencePlugin,
    TocPlugin,
    FrontMatterPlugin,
    SectionPlugin,
    HeaderFooterPlugin,
    ListFormattingPlugin,
    ParagraphTypesPlugin,
    TablePlugin,
    ImagePlugin,
    FormulaPlugin,
    FootnoteEndnotePlugin,
    AppendixPlugin,
    BibliographyPlugin,
    TechnicalContentPlugin,
    TypographyPlugin,
)


def default_plugins() -> list[RefinementPlugin]:
    from .micro_typography.plugin import MicroTypographyPlugin

    return [plugin_type() for plugin_type in DEFAULT_PLUGIN_TYPES] + [MicroTypographyPlugin()]


def _policy_review(
    plugin: BasePlugin,
    action: str,
    code: str,
    message: str,
    *,
    source_ids: Iterable[str] = (),
    object_id: str = "",
    details: dict[str, Any] | None = None,
) -> ReviewItem | None:
    if action == "preserve":
        return None
    return plugin._review(
        code, message, source_ids=source_ids, object_id=object_id,
        severity="error" if action == "block" else "review",
        blocking=action == "block", details=details,
    )


def _reference_kind(label: str) -> str:
    lower = label.lower()
    if label == "图" or lower == "figure":
        return "figure"
    if label == "表" or lower == "table":
        return "table"
    return "formula"


def _pattern_kind(prefix: str) -> str:
    lower = prefix.lower()
    if "图" in prefix or "figure" in lower:
        return "figure"
    if "表" in prefix or "table" in lower:
        return "table"
    if "式" in prefix or "equation" in lower:
        return "formula"
    if "附录" in prefix:
        return "appendix"
    return "heading"


def _number(value: str) -> str:
    return re.sub(r"\s+", "", value).replace("．", ".").upper()


def _append_unique_target(index: dict[tuple[str, str], list[Any]], key: tuple[str, str], target: Any) -> None:
    values = index.setdefault(key, [])
    if not any(str(item.object_id) == str(target.object_id) for item in values):
        values.append(target)


def _body_start_candidates(context: RefinementContext, configured_anchor: str) -> list[Any]:
    nodes = [node for node in context.document_tree.nodes.values() if node.source_refs]
    if configured_anchor not in {"", "auto"}:
        return [
            node for node in nodes
            if source_id_of(node.source_refs[0]) == configured_anchor
        ]
    headings = [
        node for node in nodes
        if node.node_type == "heading" and int(node.metadata.get("level", 1)) == 1
    ]
    headings.sort(key=lambda node: _source_order(source_id_of(node.source_refs[0])))
    return headings[:1]


def _source_order(value: str) -> int:
    match = re.fullmatch(r"src_(\d+)", str(value))
    return int(match.group(1)) if match else -1


def _caption_will_own_bookmark(context: RefinementContext, node: Any) -> bool:
    if (
        node.node_type != "caption"
        or not context.config.plugin_enabled("caption")
        or not context.config.caption.get("upgrade_manual", True)
        or not node.source_refs
    ):
        return False
    match = _CAPTION.match(node.text)
    if match and _reference_kind(match.group("label")) == "formula" and context.config.formula.get("numbering", "chapter") == "preserve":
        return False
    target = context.object_registry.for_node(str(node.metadata.get("target_node_id", "")))
    source_id = source_id_of(node.source_refs[0])
    raw = context.raw_for_source(source_id)
    if match is None or target is None or (raw and raw.content_features.get("has_field")):
        return False
    paragraph_map = context.paragraph_map(source_id)
    if paragraph_map is None:
        return True
    start, end = match.span("number")
    return not any(run.risk_flags for run in paragraph_map.slices_for(TextSpan(start, end)))


def _caption_field_components(profile: dict[str, Any], sequence: str, cached_result: str) -> list[dict[str, str]]:
    number_format = str(profile.get("number_format", "ARABIC"))
    mode = str(profile.get("mode", "sequence"))
    separator = str(profile.get("separator", "-"))
    chapter_level = max(1, min(9, int(profile.get("chapter_level", 1))))
    match = re.fullmatch(r"(?P<chapter>[A-Za-z]?\d+)(?P<separator>[-.．])(?P<item>\d+)", cached_result)
    if mode == "chapter" and match:
        visible_separator = separator or match.group("separator")
        return [
            {"instruction": f"STYLEREF {chapter_level} \\s", "cached_result": match.group("chapter")},
            {"text": visible_separator},
            {"instruction": f"SEQ {sequence} \\s {chapter_level} \\* {number_format}", "cached_result": match.group("item")},
        ]
    return [{"instruction": f"SEQ {sequence} \\* {number_format}", "cached_result": cached_result}]


def _header_footer_token_counts(value: dict[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    payloads = [value.get("patterns", {})]
    payloads.extend(item.get("patterns", {}) for item in value.get("section_overrides", []) if isinstance(item, dict))
    for payload in payloads:
        if not isinstance(payload, dict):
            continue
        for story in payload.values():
            patterns = story.values() if isinstance(story, dict) else (story,)
            for pattern in patterns:
                for field_type in re.findall(r"\{(PAGE|NUMPAGES|SECTIONPAGES|STYLEREF)(?::[^{}]+)?\}", str(pattern)):
                    counts[field_type] = counts.get(field_type, 0) + 1
    return counts


def _header_footer_settings_for_role(value: dict[str, Any], role: str) -> dict[str, Any]:
    result = {key: item for key, item in value.items() if key != "section_overrides"}
    for override in value.get("section_overrides", []):
        if not isinstance(override, dict) or str(override.get("role", "")) != role:
            continue
        for key, item in override.items():
            if key == "patterns" and isinstance(item, dict):
                merged = dict(result.get("patterns") or {})
                for story, patterns in item.items():
                    merged[story] = {**dict(merged.get(story) or {}), **dict(patterns or {})}
                result["patterns"] = merged
            elif key not in {"index", "role"}:
                result[key] = item
    return result
