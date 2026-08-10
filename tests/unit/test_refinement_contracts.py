from __future__ import annotations

from pathlib import Path

import pytest

from document_engine.refinement.config import RefinementConfig, resolve_refinement_config
from document_engine.refinement.conflict_detector import detect_intent_conflicts
from document_engine.refinement.contracts import ExpectedEffects, RefinementIntent, RefinementPlan, TextSpan, aggregate_expected_effects
from document_engine.refinement.dependency_graph import DependencyGraphError, topological_sort
from document_engine.refinement.object_identity import deterministic_bookmark_name
from document_engine.refinement.plan_compiler import RefinementPlanCompiler
from document_engine.refinement.policy import automatic_writes_allowed, on_failure_for
from document_engine.renderer.docx_inplace_compiler import _validate_effect_budget
from document_engine.render_tree.schema import RenderNode, RenderTree
from document_engine.utils.errors import DocumentEngineError


def _intent(identifier: str, start: int, end: int) -> RefinementIntent:
    return RefinementIntent(
        intent_id=identifier,
        plugin="test",
        action="text.replace_span",
        domain="typography",
        target_object_id="",
        source_ids=["src_000001"],
        anchor="replace_span",
        text_span=TextSpan(start, end),
        depends_on=[],
        preconditions={},
        expected_effects=ExpectedEffects(literal_business_text_change_allowed=True),
        risk="low",
        on_failure="rollback_group",
        idempotency_key=f"idem:{identifier}",
        rollback_group="rg:test",
        rule_id="test.rule.v1",
        confidence=1.0,
        reason="test",
    )


def test_text_span_relations_and_validation() -> None:
    left = TextSpan(2, 5)
    assert left.length == 3
    assert left.overlaps(TextSpan(4, 8))
    assert left.contains(TextSpan(3, 4))
    assert left.adjacent(TextSpan(5, 7))
    assert not left.overlaps(TextSpan(5, 7))
    with pytest.raises(ValueError):
        TextSpan(4, 3)


def test_dependency_sort_reports_missing_and_cycles() -> None:
    assert topological_sort({"inventory": (), "objects": ("inventory",), "caption": ("objects",)}) == ["inventory", "objects", "caption"]
    with pytest.raises(DependencyGraphError, match="Missing"):
        topological_sort({"caption": ("objects",)})
    with pytest.raises(DependencyGraphError, match="cycle"):
        topological_sort({"a": ("b",), "b": ("a",)})


def test_conflict_detector_uses_single_writer_spans() -> None:
    issues = detect_intent_conflicts([_intent("a", 2, 6), _intent("b", 5, 8)])
    assert issues == [
        {
            "code": "text_span_multi_writer",
            "source_id": "src_000001",
            "intent_ids": ["a", "b"],
            "blocking": True,
        }
    ]
    assert not detect_intent_conflicts([_intent("a", 2, 5), _intent("b", 5, 8)])


def test_refinement_config_strict_schema_and_precedence(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unknown"):
        RefinementConfig.from_dict({"unknown": True})
    profile = tmp_path / "refinement.yaml"
    profile.write_text("refinement:\n  enabled: true\n  mode: dry_run\n  toc:\n    levels: [1, 4]\n", encoding="utf-8")
    loaded = RefinementConfig.load(profile)
    assert loaded.enabled and loaded.mode == "dry_run" and loaded.toc["levels"] == [1, 4]
    resolved = resolve_refinement_config(
        company_rules={"toc": {"levels": [1, 2]}},
        template={"toc": {"levels": [1, 4]}},
        explicit={"toc": {"levels": [2, 5]}},
    )
    assert resolved.toc["levels"] == [2, 5]
    assert resolve_refinement_config().enabled is False
    assert RefinementConfig.from_dict({"unknown": True, "strict": False}).enabled is True
    assert not RefinementConfig(enabled=False).plugin_enabled("toc")
    assert not RefinementConfig().plugin_enabled("does_not_exist")


def test_default_refinement_scope_adds_conservative_micro_layer_after_opt_in() -> None:
    config = RefinementConfig()
    enabled = {name for name in config.plugin_sections() if config.plugin_enabled(name)}
    assert enabled == {"table", "image", "micro_typography"}
    assert config.table["width_policy"] == "preserve"
    assert config.table["row_break_policy"] == "auto"
    assert config.image["preserve_aspect_ratio"] is True
    assert config.image["floating_policy"] == "preserve"
    assert config.micro_typography["safety_level"] == "conservative"
    assert config.micro_typography["cleanup"]["spaces"]["enabled"] is False
    assert config.micro_typography["cleanup"]["blank_paragraphs"]["enabled"] is False
    assert config.field_update["backend"] == "none"
    assert config.field_update["fallback"] == "none"
    assert config.field_update["require_fresh_results"] is False


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"mode": "unknown"}, "mode"),
        ({"field_update": {"backend": "unknown"}}, "backend"),
        ({"field_update": {"fallback": "unknown"}}, "fallback"),
        ({"field_update": {"timeout_seconds": 0}}, "timeout"),
        ({"toc": {"levels": [4, 2]}}, "levels"),
        ({"section": {"wide_table_landscape": "yes"}}, "wide_table_landscape"),
        ({"quality": {"fail_on_package_damage": "yes"}}, "fail_on_package_damage"),
        ({"table": []}, "table"),
        ({"table": {"boder_preset": "grid"}}, "boder_preset"),
    ],
)
def test_refinement_config_rejects_invalid_nested_values(payload, message) -> None:
    with pytest.raises(ValueError, match=message):
        RefinementConfig.from_dict(payload)


def test_refinement_config_rejects_non_mapping_profile(tmp_path: Path) -> None:
    profile = tmp_path / "invalid.yaml"
    profile.write_text("- invalid\n", encoding="utf-8")
    with pytest.raises(ValueError, match="object"):
        RefinementConfig.load(profile)


def test_legacy_row_break_flag_is_normalized_before_default_merge() -> None:
    assert RefinementConfig.from_dict({"table": {"allow_row_break": False}}).table["row_break_policy"] == "avoid"
    assert RefinementConfig.from_dict({"table": {"allow_row_break": True}}).table["row_break_policy"] == "allow"


def test_conflicts_cover_idempotency_composable_and_object_actions() -> None:
    first = _intent("first", 0, 4)
    duplicate = _intent("duplicate", 4, 8)
    duplicate.idempotency_key = first.idempotency_key
    left = _intent("left", 10, 15)
    right = _intent("right", 12, 14)
    left.preconditions["composable"] = True
    right.preconditions["composable"] = True
    insert = _intent("insert", 20, 21)
    insert.action = "toc.insert"
    insert.target_object_id = "document"
    replace = _intent("replace", 22, 23)
    replace.action = "toc.replace"
    replace.target_object_id = "document"

    issues = detect_intent_conflicts([first, duplicate, left, right, insert, replace])
    codes = {item["code"] for item in issues}
    assert "duplicate_idempotency_key" in codes
    assert "incompatible_object_operations" in codes
    assert not [item for item in issues if item.get("intent_ids") == ["left", "right"]]


def test_expected_effect_aggregation_merges_all_change_classes() -> None:
    first = _intent("first", 0, 1)
    first.expected_effects = ExpectedEffects(
        field_delta={"SEQ": 1},
        bookmark_delta=1,
        paragraph_delta=2,
        table_delta=1,
        section_delta=2,
        relationship_delta=1,
        visible_field_result_change_allowed=True,
        literal_business_text_change_allowed=True,
        media_invariant=False,
        relationship_invariant=False,
        style_changes=["caption.figure"],
        numbering_changes=["figure"],
    )
    second = _intent("second", 1, 2)
    second.expected_effects = ExpectedEffects(field_delta={"SEQ": 2})
    aggregate = aggregate_expected_effects([first, second])
    assert aggregate.field_delta == {"SEQ": 3}
    assert aggregate.bookmark_delta == 1 and aggregate.section_delta == 2
    assert aggregate.visible_field_result_change_allowed and aggregate.literal_business_text_change_allowed
    assert not aggregate.media_invariant and not aggregate.relationship_invariant


def test_exact_effect_enforcement_rejects_silent_under_application() -> None:
    result = {
        "expected_effects": {"field_delta": {"SEQ": 1}, "enforcement": "exact"},
        "actual_effects": {"field_delta": {}},
        "actual_value": {"status": "written"},
    }
    validation = _validate_effect_budget(result)
    assert validation["status"] == "failed"
    assert validation["issues"] == [{
        "code": "required_field_effect_missing", "field_type": "SEQ",
        "expected": 1, "actual": 0,
    }]

    result["actual_value"] = {"status": "reused"}
    assert _validate_effect_budget(result)["status"] == "passed"


def test_risk_policy_is_conservative_only_when_required() -> None:
    assert automatic_writes_allowed(["revision", "drawing"]) == (False, ["revision"])
    assert automatic_writes_allowed(["drawing"], strict=False) == (True, [])
    assert on_failure_for("critical", strict=False) == "rollback_group"
    assert on_failure_for("low", strict=True) == "rollback_group"
    assert on_failure_for("low", strict=False) == "review"


def test_bookmark_name_is_stable_safe_and_reusable() -> None:
    value = deterministic_bookmark_name("figure:src_000031")
    assert value == deterministic_bookmark_name("figure:src_000031", {value})
    assert value[0].isalpha() and len(value) <= 40
    assert set(value) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_")


def test_plan_and_legacy_render_tree_roundtrip() -> None:
    plan = RefinementPlan(source_sha256="sha256:a", tree_hash="sha256:b", template_hash="sha256:c", config_hash="sha256:d", intents=[_intent("a", 0, 1)])
    assert RefinementPlan.from_dict(plan.to_dict()).to_dict() == plan.to_dict()
    legacy = RenderTree.from_dict({"version": "render-tree-v3", "root_id": "document", "nodes": {}})
    assert legacy.version == "render-tree-v3"


def test_plan_compiler_validates_capabilities_and_updates_report() -> None:
    intent = _intent("heading", 0, 1)
    intent.action = intent.handler = "numbering.apply_heading"
    intent.anchor = "inside"
    intent.text_span = None
    intent.target_node_id = "document"
    tree = RenderTree(
        nodes={"document": RenderNode("document", "document")},
        config={
            "capability_report": {
                "features": [{"feature": "numbering", "status": "metadata_only", "requested": True}],
                "metadata_only_features": ["numbering"],
                "unsupported_requested_features": [],
            }
        },
    )
    plan = RefinementPlan(intents=[intent], required_capabilities=["numbering.multilevel"])
    compiled = RefinementPlanCompiler().compile(tree, plan)
    assert compiled.refinement["operation_count"] == 1
    assert compiled.config["capability_report"]["features"][0]["status"] == "supported"
    assert compiled.config["capability_report"]["fully_executable"] is True

    unsupported = RefinementPlan(intents=[intent], required_capabilities=["missing.capability"])
    with pytest.raises(DocumentEngineError, match="unavailable"):
        RefinementPlanCompiler().compile(RenderTree(nodes={"document": RenderNode("document", "document")}), unsupported)
