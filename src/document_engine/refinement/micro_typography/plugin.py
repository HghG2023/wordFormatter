from __future__ import annotations

from document_engine.contracts.source_reference import source_id_of
from document_engine.quality.micro_typography_validation import validate_micro_typography_plan
from document_engine.refinement.context import RefinementContext
from document_engine.refinement.contracts import FeatureFindings, FeaturePlan, RefinementIntent, ReviewItem

from .analyzer import MicroTypographyAnalyzer
from .contracts import MicroTypographyAnalysis, MicroTypographyPlan
from .planner import MicroTypographyPlanner


class MicroTypographyPlugin:
    name = "micro_typography"
    depends_on = (
        "front_matter", "heading_numbering", "caption", "cross_reference", "toc", "section",
        "table", "image", "formula", "header_footer", "list_formatting", "paragraph_types",
        "footnote_endnote", "appendix", "bibliography", "technical_content", "typography",
    )
    capabilities = frozenset({
        "micro_typography.character_profile", "run_span.split", "micro_typography.exact_replace",
        "micro_typography.safe_paragraph_delete", "micro_typography.table_profile",
        "table.cell_alignment", "table.paragraph_normalization", "table.header_repeat",
    })

    def __init__(self) -> None:
        self.last_analysis: MicroTypographyAnalysis | None = None
        self.last_plan: MicroTypographyPlan | None = None

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        if not context.source_path:
            raise ValueError("Micro-typography planning requires the immutable source_path in RefinementContext")
        roles: dict[str, str] = {}
        for node in context.document_tree.nodes.values():
            for ref in node.source_refs:
                roles[source_id_of(ref)] = node.semantic_role or node.node_type
        self.last_analysis = MicroTypographyAnalyzer(context.config.micro_typography).analyze(
            context.source_path,
            semantic_roles=roles,
            object_ids=context.object_registry.by_source,
        )
        return FeatureFindings(
            plugin=self.name,
            facts=[{"analysis": self.last_analysis}],
            metrics=dict(self.last_analysis.metrics),
        )

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        analysis = self.last_analysis or findings.facts[0]["analysis"]
        self.last_plan = MicroTypographyPlanner(context.config.micro_typography).plan(analysis)
        node_by_source = {
            source_id_of(ref): node.node_id
            for node in context.document_tree.nodes.values()
            for ref in node.source_refs
        }
        for intent in self.last_plan.intents:
            source_ids = intent.get("source_ids", [])
            if source_ids:
                intent["target_node_id"] = node_by_source.get(source_ids[0], context.document_tree.root_id)
        plan = FeaturePlan(
            plugin=self.name,
            required_capabilities={
                capability
                for intent in self.last_plan.intents
                for capability in intent.get("preconditions", {}).get("required_capabilities", [])
            },
            generated_artifacts={
                "micro_typography_inventory.json", "language_span_report.json", "resolved_text_policies.json",
                "cleanup_findings.json", "micro_typography_plan.json", "micro_typography_execution_report.json",
                "text_fidelity_report.json", "cleanup_integrity_report.json", "layout_convergence_report.json",
                "micro_typography_review_items.json",
            },
        )
        plan.intents = [RefinementIntent.from_dict(value) for value in self.last_plan.intents]
        plan.review_items = [_review(value) for value in self.last_plan.review_items]
        return plan

    def validate(self, context: RefinementContext, plan: FeaturePlan) -> list[ReviewItem]:
        if self.last_plan is None:
            return []
        result = validate_micro_typography_plan(self.last_plan)
        return [
            ReviewItem(
                review_id="", code=str(issue["code"]), severity="error",
                message="Micro-typography plan contract validation failed.", plugin=self.name,
                blocking=True, rule_id="micro_typography.contract.v2", details=issue,
            )
            for issue in result["issues"]
        ]


def _review(value: dict) -> ReviewItem:
    return ReviewItem(
        review_id=str(value.get("review_id", "")), code=str(value.get("code", "micro_typography_review")),
        severity=str(value.get("severity", "review")), message=str(value.get("reason", value.get("code", "Review required"))),
        plugin="micro_typography", source_ids=[str(value.get("source_id"))] if value.get("source_id") else [],
        target_object_id=str(value.get("object_id", "")), blocking=bool(value.get("blocking", False)),
        rule_id="micro_typography.review.v2", details=dict(value),
    )
