from __future__ import annotations

import platform
from typing import Iterable

from document_engine import __version__
from document_engine.utils.hashing import canonical_hash

from .conflict_detector import detect_intent_conflicts
from .context import RefinementContext
from .contracts import FeaturePlan, RefinementPlan, ReviewItem
from .dependency_graph import DependencyGraphError, topological_sort
from .feature_plugins import default_plugins
from .plugin import RefinementPlugin
from .policy import on_failure_for


class RefinementOrchestrator:
    """Discover, isolate, order, merge, and validate plan-only plugins."""

    def __init__(self, plugins: Iterable[RefinementPlugin] | None = None) -> None:
        self._plugins: dict[str, RefinementPlugin] = {}
        for plugin in plugins or default_plugins():
            self.register(plugin)

    def register(self, plugin: RefinementPlugin) -> None:
        if not plugin.name or plugin.name in self._plugins:
            raise ValueError(f"Duplicate or empty refinement plugin name: {plugin.name!r}")
        self._plugins[plugin.name] = plugin

    @property
    def plugins(self) -> dict[str, RefinementPlugin]:
        return dict(self._plugins)

    def plan(self, context: RefinementContext) -> RefinementPlan:
        plan = RefinementPlan(
            source_sha256=context.source_sha256,
            tree_hash=context.tree_hash,
            template_hash=context.template_hash,
            config_hash=context.config_hash,
            tool_version=__version__,
            template_version=context.template_version,
            execution_environment={"platform": platform.system(), "python": platform.python_version()},
            fail_on_unplanned_change=context.config.fail_on_unplanned_change,
            quality_policy=dict(context.config.quality),
            fallback_styles=(
                dict(context.config.style_fallbacks.get("styles", {}))
                if context.config.style_fallbacks.get("enabled", True) else {}
            ),
            status="disabled" if not context.config.enabled else "planned",
        )
        if not context.config.enabled:
            return plan

        global_blockers = _global_blockers(context)
        if global_blockers:
            plan.status = "blocked"
            plan.review_items.extend(global_blockers)
            return _assign_review_ids(plan)

        enabled = {
            name: plugin
            for name, plugin in self._plugins.items()
            if name == "object_identity" or context.config.plugin_enabled(name)
        }
        try:
            order = topological_sort({name: tuple(dep for dep in plugin.depends_on if dep in enabled) for name, plugin in enabled.items()})
        except DependencyGraphError as exc:
            plan.status = "blocked"
            plan.review_items.append(ReviewItem(
                review_id="",
                code="plugin_dependency_invalid",
                severity="error",
                message=str(exc),
                plugin="orchestrator",
                blocking=True,
                rule_id="orchestrator.dependencies.v1",
            ))
            return _assign_review_ids(plan)

        feature_plans: dict[str, FeaturePlan] = {}
        for name in order:
            plugin = enabled[name]
            try:
                findings = plugin.analyze(context)
                feature_plan = plugin.plan(context, findings)
                if context.config.mode == "audit_only":
                    feature_plan.intents.clear()
                for intent in feature_plan.intents:
                    intent.on_failure = on_failure_for(intent.risk, strict=context.config.strict)
                feature_plan.review_items.extend(plugin.validate(context, feature_plan))
                feature_plans[name] = feature_plan
            except Exception as exc:
                feature_plans[name] = FeaturePlan(
                    plugin=name,
                    review_items=[ReviewItem(
                        review_id="",
                        code="plugin_failed",
                        severity="error" if context.config.strict else "review",
                        message=f"Plugin '{name}' failed without modifying the document.",
                        plugin=name,
                        blocking=context.config.strict,
                        rule_id=f"{name}.failure_isolation.v1",
                        details={"error_type": type(exc).__name__, "message": str(exc)},
                    )],
                )

        plan.enabled_plugins = order
        for name in order:
            feature_plan = feature_plans[name]
            plan.intents.extend(feature_plan.intents)
            plan.review_items.extend(feature_plan.review_items)
            plan.required_semantic_roles.extend(feature_plan.required_semantic_roles)
            plan.required_capabilities.extend(feature_plan.required_capabilities)
            plan.generated_artifacts.extend(feature_plan.generated_artifacts)

        _assign_intent_ids(plan, enabled)
        for conflict in detect_intent_conflicts(plan.intents):
            plan.review_items.append(ReviewItem(
                review_id="",
                code=str(conflict["code"]),
                severity="error",
                message="The refinement plan contains conflicting write ownership.",
                plugin="orchestrator",
                blocking=bool(conflict.get("blocking", True)),
                rule_id="orchestrator.single_writer.v1",
                details=conflict,
            ))
        contract_issues = plan.validate()
        for issue in contract_issues:
            plan.review_items.append(ReviewItem(
                review_id="",
                code=str(issue["code"]),
                severity="error",
                message="The refinement plan failed contract validation.",
                plugin="orchestrator",
                blocking=True,
                rule_id="orchestrator.contract.v1",
                details=issue,
            ))
        if any(item.blocking for item in plan.review_items):
            plan.status = "blocked"
        elif context.config.mode == "audit_only":
            plan.status = "audit_only"
        elif plan.review_items:
            plan.status = "review_required"
        return _assign_review_ids(plan)


def _assign_intent_ids(plan: RefinementPlan, plugins: dict[str, RefinementPlugin]) -> None:
    by_plugin: dict[str, list] = {}
    id_mapping: dict[str, str] = {}
    for intent in plan.intents:
        original_id = intent.intent_id
        fingerprint = canonical_hash({
            "plugin": intent.plugin,
            "action": intent.action,
            "target": intent.target_object_id,
            "sources": intent.source_ids,
            "span": intent.text_span.to_dict() if intent.text_span else None,
            "value": intent.value,
            "rule": intent.rule_id,
        })
        intent.intent_id = f"intent_{fingerprint.split(':', 1)[1][:20]}"
        if original_id:
            id_mapping[original_id] = intent.intent_id
        intent.idempotency_key = f"idem:{fingerprint.split(':', 1)[1]}"
        by_plugin.setdefault(intent.plugin, []).append(intent)
    for intent in plan.intents:
        plugin = plugins[intent.plugin]
        dependency_ids = []
        source_set = set(intent.source_ids)
        for dependency_name in plugin.depends_on:
            candidates = by_plugin.get(dependency_name, [])
            if intent.target_object_id in {"document", "document:page_numbering", "generated:toc"}:
                related = candidates
            else:
                related = [
                    dependency
                    for dependency in candidates
                    if (
                        bool(intent.target_object_id)
                        and dependency.target_object_id == intent.target_object_id
                    )
                    or bool(source_set & set(dependency.source_ids))
                ]
            dependency_ids.extend(dependency.intent_id for dependency in related)
        local_dependencies = [id_mapping.get(value, value) for value in intent.depends_on]
        intent.depends_on = sorted(set(local_dependencies + dependency_ids))


def _assign_review_ids(plan: RefinementPlan) -> RefinementPlan:
    for item in plan.review_items:
        if not item.review_id:
            digest = canonical_hash({
                "code": item.code,
                "plugin": item.plugin,
                "sources": item.source_ids,
                "object": item.target_object_id,
                "details": item.details,
            }).split(":", 1)[1]
            item.review_id = f"review_{digest[:20]}"
    return plan


def _global_blockers(context: RefinementContext) -> list[ReviewItem]:
    blockers = []
    if context.inventory.protected_document:
        blockers.append(("document_protected", "The input document is protected; automatic structural writes are blocked."))
    if context.inventory.signed_document:
        blockers.append(("document_signed", "The input package is digitally signed; modification would invalidate the signature."))
    if context.inventory.macro_enabled:
        blockers.append(("macro_enabled_document", "Macro-enabled document content is not executed or modified by the refinement subsystem."))
    if context.config.native_inventory.get("reject_broken_nested_fields", True) and any(item.broken for item in context.inventory.fields):
        blockers.append(("broken_native_fields", "Broken native fields must be repaired or explicitly reviewed before automatic writes."))
    return [
        ReviewItem(
            review_id="",
            code=code,
            severity="error",
            message=message,
            plugin="orchestrator",
            blocking=True,
            rule_id=f"orchestrator.{code}.v1",
        )
        for code, message in blockers
    ]
