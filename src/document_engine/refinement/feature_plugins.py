from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable

from document_engine.contracts.source_reference import source_id_of

from .context import RefinementContext
from .contracts import ExpectedEffects, FeatureFindings, FeaturePlan, RefinementIntent, ReviewItem, TextSpan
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
        facts = [item.to_dict() for item in context.object_registry.objects.values()]
        return FeatureFindings(self.name, facts=facts, metrics={"object_count": len(facts)})

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, required_capabilities=set(self.capabilities))
        existing = {item.name for item in context.inventory.bookmarks if not item.broken}
        for fact in findings.facts:
            if fact["bookmark_name"] in existing:
                continue
            plan.intents.append(self._intent(
                action="bookmark.add",
                domain="bookmark",
                object_id=fact["object_id"],
                source_ids=[fact["source_id"]],
                effects=ExpectedEffects(bookmark_delta=1),
                reason="Create a stable, reusable navigation target for a semantic object.",
                value={"name": fact["bookmark_name"], "bookmark_id": fact.get("bookmark_id")},
                target_node_id=fact["tree_node_id"],
                preconditions={"expected_object_type": fact["object_type"]},
            ))
        return plan


class HeadingNumberingPlugin(BasePlugin):
    name = "heading_numbering"
    depends_on = ("object_identity",)
    capabilities = frozenset({"numbering.multilevel", "paragraph.pagination"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        facts, reviews = [], []
        for node in context.document_tree.nodes.values():
            if node.node_type != "heading":
                continue
            source_id = source_id_of(node.source_refs[0]) if node.source_refs else ""
            match = _HEADING_NUMBER.match(node.text)
            facts.append({
                "node_id": node.node_id,
                "source_id": source_id,
                "object_id": context.object_registry.by_node.get(node.node_id, ""),
                "level": int(node.metadata.get("level", 1)),
                "has_manual_number": bool(match and match.group(0).strip()),
                "text_span": [match.start(), match.end()] if match else None,
            })
            if match:
                reviews.append(self._review(
                    "manual_heading_number_preserved",
                    "The heading contains a manual number; it was preserved because safe span removal requires an explicit policy proof.",
                    source_ids=[source_id],
                    object_id=context.object_registry.by_node.get(node.node_id, ""),
                ))
        return FeatureFindings(self.name, facts=facts, review_items=reviews)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, review_items=list(findings.review_items), required_capabilities=set(self.capabilities))
        for fact in findings.facts:
            if fact["has_manual_number"]:
                continue
            plan.intents.append(self._intent(
                action="numbering.apply_heading",
                domain="numbering",
                object_id=fact["object_id"],
                source_ids=[fact["source_id"]],
                effects=ExpectedEffects(numbering_changes=[f"heading.level_{fact['level']}"]),
                reason="Bind a semantic heading to the native multilevel list definition.",
                value={
                    "level": fact["level"],
                    "scheme": context.config.heading_numbering.get("scheme", "chapter_decimal"),
                    "appendix_scheme": context.config.heading_numbering.get("appendix_scheme", "alpha_decimal"),
                },
                target_node_id=fact["node_id"],
            ))
        return plan


class CaptionPlugin(BasePlugin):
    name = "caption"
    depends_on = ("object_identity", "heading_numbering")
    capabilities = frozenset({"field.seq", "run_span.replace"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        facts, reviews = [], []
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
                reviews.append(self._review(
                    "caption_unresolved",
                    "Caption numbering was left unchanged because its number span or target was not unique.",
                    source_ids=[source_id],
                    object_id=target.object_id if target else "",
                ))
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
            facts.append({
                "node_id": node.node_id,
                "source_id": source_id,
                "target_object_id": target.object_id,
                "bookmark_name": target.bookmark_name,
                "caption_type": caption_type,
                "start": start,
                "end": end,
                "cached_result": match.group("number"),
            })
        return FeatureFindings(self.name, facts=facts, review_items=reviews)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, review_items=list(findings.review_items), required_capabilities=set(self.capabilities))
        for fact in findings.facts:
            sequence = {"figure": "Figure", "table": "Table", "formula": "Equation"}.get(fact["caption_type"], fact["caption_type"].title())
            plan.intents.append(self._intent(
                action="field.create_seq",
                domain="field",
                object_id=fact["target_object_id"],
                source_ids=[fact["source_id"]],
                anchor="replace_span",
                span=TextSpan(fact["start"], fact["end"]),
                effects=ExpectedEffects(
                    field_delta={"SEQ": 1},
                    visible_field_result_change_allowed=True,
                    generated_text_classification="field_result",
                ),
                reason="Upgrade only the manual caption number span to a native SEQ field.",
                value={
                    "instruction": f"SEQ {sequence} \\* ARABIC",
                    "cached_result": fact["cached_result"],
                    "sequence": sequence,
                },
                target_node_id=fact["node_id"],
                preconditions={"bookmark_name": fact["bookmark_name"]},
            ))
        return plan


class CrossReferencePlugin(BasePlugin):
    name = "cross_reference"
    depends_on = ("caption", "object_identity")
    capabilities = frozenset({"field.ref", "field.pageref", "run_span.replace"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        target_index: dict[tuple[str, str], list[Any]] = {}
        for node in context.document_tree.nodes.values():
            if node.node_type == "caption":
                match = _CAPTION.match(node.text)
                target = context.object_registry.for_node(str(node.metadata.get("target_node_id", "")))
                if match and target:
                    kind = _reference_kind(match.group("label"))
                    target_index.setdefault((kind, _number(match.group("number"))), []).append(target)
            elif node.node_type == "heading":
                match = _HEADING_NUMBER.match(node.text)
                target = context.object_registry.for_node(node.node_id)
                if match and target:
                    value = _number(match.group("number"))
                    target_index.setdefault(("heading", value), []).append(target)
                    if value.isalpha():
                        target_index.setdefault(("appendix", value), []).append(target)
        facts, reviews = [], []
        for node in context.document_tree.nodes.values():
            if node.node_type not in {"paragraph", "references", "reference", "reference_normal"}:
                continue
            source_id = source_id_of(node.source_refs[0]) if node.source_refs else ""
            raw = context.raw_for_source(source_id)
            if raw and raw.content_features.get("has_field"):
                continue
            paragraph_map = context.paragraph_map(source_id)
            if paragraph_map and paragraph_map.risk_flags:
                continue
            for pattern in _REFERENCE_PATTERNS:
                for match in pattern.finditer(node.text):
                    kind = _pattern_kind(match.group("prefix"))
                    candidates = target_index.get((kind, _number(match.group("number"))), [])
                    if len(candidates) != 1:
                        reviews.append(self._review(
                            "reference_target_not_unique",
                            "Manual reference was preserved because its target did not resolve uniquely.",
                            source_ids=[source_id],
                            details={"kind": kind, "identifier": match.group("number"), "candidate_count": len(candidates)},
                        ))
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
        return FeatureFindings(self.name, facts=facts, review_items=reviews)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, review_items=list(findings.review_items), required_capabilities=set(self.capabilities))
        for fact in findings.facts:
            switches = " \\h" if context.config.cross_reference.get("hyperlink", True) else ""
            plan.intents.append(self._intent(
                action="field.create_ref",
                domain="field",
                object_id=fact["target_object_id"],
                source_ids=[fact["source_id"]],
                anchor="replace_span",
                span=TextSpan(fact["start"], fact["end"]),
                effects=ExpectedEffects(field_delta={"REF": 1}, visible_field_result_change_allowed=True, generated_text_classification="field_result"),
                reason="Replace only the uniquely resolved manual reference number with REF.",
                value={
                    "instruction": f"REF {fact['bookmark_name']}{switches}",
                    "cached_result": fact["cached_result"],
                    "bookmark_name": fact["bookmark_name"],
                },
                target_node_id=fact["node_id"],
            ))
        return plan


class TocPlugin(BasePlugin):
    name = "toc"
    depends_on = ("heading_numbering", "cross_reference")
    capabilities = frozenset({"field.toc", "paragraph.insert"})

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
            for node in context.document_tree.nodes.values():
                source_id = source_id_of(node.source_refs[0]) if node.source_refs else ""
                if configured not in {"", "auto"} and source_id == configured:
                    candidates.append(node)
                elif configured in {"", "auto"} and node.text.strip() in {"目录", "目 录", "Contents", "Table of Contents"}:
                    candidates.append(node)
            if len(candidates) == 1:
                node = candidates[0]
                facts.append({"existing": False, "node_id": node.node_id, "source_id": source_id_of(node.source_refs[0])})
            else:
                reviews.append(self._review(
                    "toc_anchor_not_unique",
                    "TOC insertion was skipped because no unique, policy-approved insertion anchor exists.",
                    details={"candidate_count": len(candidates)},
                ))
        return FeatureFindings(self.name, facts=facts, review_items=reviews)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, review_items=list(findings.review_items), required_capabilities=set(self.capabilities), generated_artifacts={"toc"})
        for fact in findings.facts:
            if fact["existing"]:
                continue
            levels = context.config.toc.get("levels", [1, 3])
            switches = f'\\o "{int(levels[0])}-{int(levels[1])}"'
            if context.config.toc.get("hyperlinks", True):
                switches += " \\h \\z \\u"
            plan.intents.append(self._intent(
                action="toc.insert",
                domain="toc",
                object_id="generated:toc",
                source_ids=[fact["source_id"]],
                anchor="after",
                effects=ExpectedEffects(field_delta={"TOC": 1}, paragraph_delta=1, visible_field_result_change_allowed=True, generated_text_classification="toc"),
                reason="Insert one native TOC at the uniquely identified front-matter anchor.",
                value={"instruction": f"TOC {switches}", "cached_result": "右键更新目录"},
                target_node_id=fact["node_id"],
            ))
        return plan


class SectionPlugin(BasePlugin):
    name = "section"
    depends_on = ("toc",)
    capabilities = frozenset({"section.create", "section.restore", "page.numbering"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        facts, reviews = [], []
        if context.config.section.get("front_matter_roman_pages", True) and int(context.inventory.counts.get("page_numbering", 0)) == 0:
            headings = [
                node
                for node in context.document_tree.nodes.values()
                if node.node_type == "heading" and int(node.metadata.get("level", 1)) == 1 and node.source_refs
            ]
            headings.sort(key=lambda node: source_id_of(node.source_refs[0]))
            if headings:
                boundary = headings[0]
                source_id = source_id_of(boundary.source_refs[0])
                match = re.fullmatch(r"src_(\d{6})", source_id)
                if match and int(match.group(1)) > 1:
                    facts.append({"kind": "page_numbering", "node_id": boundary.node_id, "source_id": source_id})
        for node in context.document_tree.nodes.values():
            if node.node_type != "table":
                continue
            source_id = source_id_of(node.source_refs[0]) if node.source_refs else ""
            raw = context.raw_for_source(source_id)
            if raw is None:
                continue
            columns = int(raw.content_features.get("column_count", 0))
            merged = list(raw.content_features.get("merged_cells", []))
            if columns >= 8 and not merged:
                facts.append({"kind": "wide_table", "node_id": node.node_id, "source_id": source_id, "columns": columns})
            elif columns >= 8:
                reviews.append(self._review("wide_complex_table", "A wide table with merged cells requires a manual landscape-section decision.", source_ids=[source_id]))
        return FeatureFindings(self.name, facts=facts, review_items=reviews)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, review_items=list(findings.review_items), required_capabilities=set(self.capabilities))
        for fact in findings.facts:
            if fact.get("kind") == "page_numbering":
                plan.intents.append(self._intent(
                    action="section.configure_page_numbering",
                    domain="section",
                    object_id="document:page_numbering",
                    source_ids=[fact["source_id"]],
                    anchor="before",
                    effects=ExpectedEffects(section_delta=1, paragraph_delta=1, numbering_changes=["front.lower_roman", "body.decimal"]),
                    risk="medium",
                    reason="Create an explicit front-matter/body boundary with Roman and decimal page numbering.",
                    value={"front_format": "lowerRoman", "front_start": 1, "body_format": "decimal", "body_start": int(context.config.section.get("body_page_start", 1))},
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
                effects=ExpectedEffects(section_delta=2, paragraph_delta=2),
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
                },
                target_node_id=fact["node_id"],
            ))
        return plan


class FormulaPlugin(BasePlugin):
    name = "formula"
    depends_on = ("caption", "section")
    capabilities = frozenset({"formula.layout", "field.seq"})

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        facts = []
        for node in context.document_tree.nodes.values():
            source_id = source_id_of(node.source_refs[0]) if node.source_refs else ""
            raw = context.raw_for_source(source_id)
            if node.node_type == "formula" or (raw and raw.content_features.get("has_formula")):
                facts.append({"node_id": node.node_id, "source_id": source_id})
        return FeatureFindings(self.name, facts=facts)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, required_capabilities=set(self.capabilities), required_semantic_roles={"formula.normal"})
        for fact in findings.facts:
            plan.intents.append(self._intent(
                action="formula.format",
                domain="formula",
                object_id=context.object_registry.by_node.get(fact["node_id"], ""),
                source_ids=[fact["source_id"]],
                effects=ExpectedEffects(style_changes=["formula.normal"]),
                reason="Center native OMML formula content while preserving its editable representation.",
                value={"alignment": "center", "keep_together": True},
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
        return FeatureFindings(self.name, facts=[{"metadata": metadata}] if metadata else [], review_items=reviews)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, review_items=list(findings.review_items), required_capabilities=set(self.capabilities))
        for fact in findings.facts:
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
        pattern = context.config.header_footer.get("page_number_pattern")
        if pattern:
            field_types = {
                field_type: max(1, int(context.inventory.counts.get("sections", 1)))
                for field_type in ("PAGE", "NUMPAGES", "SECTIONPAGES", "STYLEREF")
                if f"{{{field_type}}}" in str(pattern)
            }
            plan.intents.append(self._intent(
                action="header_footer.set_page_fields",
                domain="header_footer",
                object_id="document",
                source_ids=[],
                effects=ExpectedEffects(field_delta=field_types, visible_field_result_change_allowed=True, generated_text_classification="header_footer"),
                reason="Apply an explicitly configured page-number field pattern.",
                value={"pattern": str(pattern)},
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
                value={"role": fact["role"]},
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
            if node.semantic_role.startswith("appendix") or re.match(r"^\s*附录\s*[A-Z]", node.text):
                facts.append({"node_id": node.node_id, "source_id": source_id_of(node.source_refs[0]), "object_id": context.object_registry.by_node.get(node.node_id, ""), "level": int(node.metadata.get("level", 1))})
        return FeatureFindings(self.name, facts=facts)

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        plan = FeaturePlan(self.name, required_capabilities=set(self.capabilities), required_semantic_roles={"appendix.heading"} if findings.facts else set())
        for fact in findings.facts:
            plan.intents.append(self._intent(
                action="appendix.format_heading",
                domain="appendix",
                object_id=fact["object_id"],
                source_ids=[fact["source_id"]],
                effects=ExpectedEffects(style_changes=["appendix.heading"], numbering_changes=["appendix.alpha_decimal"]),
                reason="Apply appendix pagination and independent alpha-decimal numbering.",
                value={"page_break_before": bool(context.config.appendix.get("page_break_before", True)), "include_in_toc": bool(context.config.appendix.get("include_in_toc", True)), "level": fact["level"], "scheme": context.config.heading_numbering.get("appendix_scheme", "alpha_decimal")},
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
        plan = FeaturePlan(self.name, required_capabilities=set(self.capabilities), required_semantic_roles={"bibliography.entry"} if findings.facts else set())
        for fact in findings.facts:
            plan.intents.append(self._intent(
                action="bibliography.format_entry",
                domain="bibliography",
                object_id="",
                source_ids=[fact["source_id"]],
                effects=ExpectedEffects(style_changes=["bibliography.entry"]),
                reason="Apply safe bibliography styling without reordering ambiguous fields.",
                value={"hanging_indent_inches": 0.25, "style": context.config.bibliography.get("style", "preserve")},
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
    TypographyPlugin,
)


def default_plugins() -> list[RefinementPlugin]:
    from .micro_typography.plugin import MicroTypographyPlugin

    return [plugin_type() for plugin_type in DEFAULT_PLUGIN_TYPES] + [MicroTypographyPlugin()]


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
