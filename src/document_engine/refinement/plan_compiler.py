from __future__ import annotations

from typing import Any

from document_engine.layout.operations import RenderOperation
from document_engine.render_tree.schema import RenderTree
from document_engine.renderer.operation_registry import default_operation_registry
from document_engine.utils.errors import DocumentEngineError

from .contracts import RefinementPlan


class RefinementPlanCompiler:
    """Compile reviewed semantic intents into backend-addressed operations."""

    def compile(self, render_tree: RenderTree, plan: RefinementPlan) -> RenderTree:
        if plan.status in {"disabled", "blocked"} or not plan.intents:
            render_tree.refinement = {
                "schema_version": plan.schema_version,
                "status": plan.status,
                "intent_count": len(plan.intents),
                "operation_count": 0,
            }
            return render_tree
        registry = default_operation_registry()
        missing_handlers = sorted({intent.handler or intent.action for intent in plan.intents} - set(registry.names()))
        missing_capabilities = sorted(set(plan.required_capabilities) - set(registry.capabilities()))
        if missing_handlers or missing_capabilities:
            raise DocumentEngineError(
                "The refinement plan requests an unavailable execution capability.",
                code="RENDER_OPERATION_FAILED",
                category="render",
                details={"missing_handlers": missing_handlers, "missing_capabilities": missing_capabilities},
            )
        existing_ids = {
            operation.operation_id
            for node in render_tree.nodes.values()
            for operation in node.operations
        }
        base_operations_by_node = {
            node_id: [operation.operation_id for operation in node.operations]
            for node_id, node in render_tree.nodes.items()
        }
        operation_by_intent = {
            intent.intent_id: _operation_id(intent.intent_id, existing_ids)
            for intent in plan.intents
        }
        source_lookup = {
            _source_id(ref): ref
            for candidate in render_tree.nodes.values()
            for ref in candidate.source_refs
        }
        for intent in sorted(plan.intents, key=lambda item: item.intent_id):
            from document_engine.application.capabilities import plugin_capability

            node_id = intent.target_node_id if intent.target_node_id in render_tree.nodes else render_tree.root_id
            node = render_tree.nodes[node_id]
            source_refs: list[Any] = []
            if intent.source_ids:
                source_refs = [source_lookup.get(source_id, source_id) for source_id in intent.source_ids]
            base_dependencies = base_operations_by_node[node_id]
            value = intent.value
            semantic_role = _semantic_role_for(intent.action, value)
            binding = _binding_for(render_tree, semantic_role) if semantic_role else None
            if binding and isinstance(value, dict):
                value = {**value, "semantic_role": semantic_role, "style_binding": binding}
            operation = RenderOperation(
                operation=intent.action,
                source_refs=source_refs,
                value=value,
                node_id=node_id,
                operation_id=operation_by_intent[intent.intent_id],
                source_id=intent.source_ids[0] if intent.source_ids else "",
                critical=intent.on_failure == "rollback_group",
                preconditions=dict(intent.preconditions),
                metadata={
                    "plugin": intent.plugin,
                    "rule_id": intent.rule_id,
                    "confidence": intent.confidence,
                    "reason": intent.reason,
                    "target_object_id": intent.target_object_id,
                    "capability_id": plugin_capability(intent.plugin, intent.action),
                },
                domain=intent.domain,
                handler=intent.handler or intent.action,
                anchor=intent.anchor,
                text_span=intent.text_span.to_dict() if intent.text_span else None,
                depends_on=sorted(set(base_dependencies + [operation_by_intent[value] for value in intent.depends_on])),
                expected_effects=intent.expected_effects.to_dict(),
                idempotency_key=intent.idempotency_key,
                rollback_group=intent.rollback_group,
                origin_intent_id=intent.intent_id,
                precondition_fingerprint=str(intent.preconditions.get("structural_fingerprint", "")),
            )
            node.operations.append(operation)
        render_tree.refinement = {
            "schema_version": plan.schema_version,
            "status": plan.status,
            "intent_count": len(plan.intents),
            "operation_count": len(plan.intents),
            "source_sha256": plan.source_sha256,
            "tree_hash": plan.tree_hash,
            "template_hash": plan.template_hash,
            "config_hash": plan.config_hash,
            "required_capabilities": sorted(set(plan.required_capabilities)),
            "available_capabilities": sorted(registry.capabilities()),
        }
        _update_capability_report(render_tree, plan)
        return render_tree


def _operation_id(intent_id: str, existing: set[str]) -> str:
    base = f"rop_{intent_id.removeprefix('intent_')}"
    candidate = base
    suffix = 1
    while candidate in existing:
        candidate = f"{base}_{suffix}"
        suffix += 1
    existing.add(candidate)
    return candidate


def _source_id(value: Any) -> str:
    return str(getattr(value, "source_id", value.get("source_id", "") if isinstance(value, dict) else value))


def _semantic_role_for(action: str, value: Any) -> str:
    if isinstance(value, dict) and value.get("semantic_role"):
        return str(value["semantic_role"])
    return {
        "formula.format": "formula.normal",
        "appendix.format_heading": "appendix.heading",
        "bibliography.format_entry": "bibliography.entry",
    }.get(action, "")


def _binding_for(render_tree: RenderTree, role: str) -> dict[str, Any] | None:
    item = next((value for value in render_tree.style_bindings.get("bindings", []) if value.get("semantic_role") == role), None)
    if item is None:
        return None
    return {"style_id": item["style_id"], "style_name": item["style_name"], "semantic_role": role}


def _update_capability_report(render_tree: RenderTree, plan: RefinementPlan) -> None:
    report = render_tree.config.setdefault("capability_report", {})
    actions = {intent.action for intent in plan.intents}
    operation_labels = {
        "numbering": sorted(action for action in actions if action.startswith("numbering.") or action == "appendix.format_heading"),
        "toc": sorted(action for action in actions if action.startswith("toc.")),
        "header_footer": sorted(action for action in actions if action.startswith("header_footer.")),
    }
    for feature in report.get("features", []):
        name = str(feature.get("feature", ""))
        values = operation_labels.get(name, [])
        if not values:
            continue
        feature.update({"requested": True, "status": "supported", "operation": "/".join(values)})
        feature.pop("message", None)
    metadata_only = [value for value in report.get("metadata_only_features", []) if value not in {name for name, values in operation_labels.items() if values}]
    report["metadata_only_features"] = metadata_only
    report["refinement_required_capabilities"] = sorted(set(plan.required_capabilities))
    report["fully_executable"] = not report.get("unsupported_requested_features") and not metadata_only
