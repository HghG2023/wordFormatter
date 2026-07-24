import json
from pathlib import Path
import shutil

from docx import Document

from document_engine.contracts.decision import StructureDecisionRequest
from document_engine.contracts.job_manifest import EngineConfig
from document_engine.cli.main import main as cli_main
from document_engine.input.package_inventory import inspect_docx_package, visible_text_hash
from document_engine.recognition.providers.rule_only import RuleOnlyDecisionProvider
from document_engine.recognition.providers.callback_provider import CallbackDecisionProvider
from document_engine.utils.json_io import from_json_file, to_json_file
from document_engine.workflow.compile import compile_workspace
from document_engine.workflow.prepare import prepare_document
from document_engine.workflow.process import process_document


ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "examples" / "enterprise" / "input.docx"
TEMPLATE = ROOT / "examples" / "enterprise" / "template_package"
EXPECTED_ROLES = ROOT / "tests" / "fixtures" / "expected_enterprise_roles.json"
EXPECTED_SNAPSHOT = ROOT / "tests" / "fixtures" / "snapshots" / "enterprise_pipeline.json"


def _config() -> EngineConfig:
    return EngineConfig(recognition_mode="rules-only", provider_type="rule-only", strictness="strict")


def test_end_to_end_enterprise_inplace_pipeline(tmp_path: Path) -> None:
    result = process_document(INPUT, TEMPLATE, tmp_path / "runs", config=_config(), template_type="docx-bundle")

    assert result["status"] == "review_required"  # reserved references role is safely passed through
    assert result["failed_operation_count"] == 0
    assert result["content_integrity"] == "passed"
    assert result["template_validation"] == "valid"
    assert result["recognition_summary"] == json.loads(EXPECTED_ROLES.read_text(encoding="utf-8"))
    assert _normalized_pipeline_snapshot(result) == json.loads(EXPECTED_SNAPSHOT.read_text(encoding="utf-8"))
    for artifact_path in result["artifacts"].values():
        assert Path(artifact_path).exists(), artifact_path

    document = Document(result["output_docx"])
    assert document.paragraphs[0].style.style_id == "CorpDocumentTitle"
    assert [document.paragraphs[index].style.style_id for index in range(1, 7)] == [f"CorpHeading{level}" for level in range(1, 7)]
    assert document.tables[0].style.style_id == "CorpTable"

    integrity = from_json_file(result["artifacts"]["content_integrity_report"])
    assert integrity["text"]["identical"] is True
    assert integrity["media"]["identical"] is True
    assert all(item["identical"] for item in integrity["protected_counts"].values())
    assert integrity["package_validation"] == {"status": "passed", "reopenable": True, "issues": []}


def test_prepare_and_external_compile_are_replayable(tmp_path: Path) -> None:
    workspace = tmp_path / "external"
    prepared = prepare_document(INPUT, TEMPLATE, workspace, config=_config(), template_type="docx-bundle")
    request = StructureDecisionRequest.from_dict(from_json_file(prepared["decision_request"]))
    response = RuleOnlyDecisionProvider().decide(request)
    response_path = workspace / "external_decision_response.json"
    to_json_file(response.to_dict(), response_path)

    first = compile_workspace(workspace, decision_response_path=response_path)
    second = compile_workspace(workspace, decision_response_path=response_path)

    assert first["recognition_summary"] == second["recognition_summary"]
    assert first["failed_operation_count"] == second["failed_operation_count"] == 0
    assert from_json_file(first["artifacts"]["tree"])["nodes"] == from_json_file(second["artifacts"]["tree"])["nodes"]


def test_mock_ai_provider_completes_the_real_compiler_path(tmp_path: Path) -> None:
    def decide(request):
        payload = RuleOnlyDecisionProvider().decide(request).to_dict()
        payload["provider"] = {"provider_type": "mock-ai", "model": "contract-fixture", "provider_version": "1"}
        return payload

    config = EngineConfig(recognition_mode="hybrid-strict", provider_type="callback", strictness="strict")
    result = process_document(
        INPUT,
        TEMPLATE,
        tmp_path / "mock-ai",
        config=config,
        template_type="docx-bundle",
        provider=CallbackDecisionProvider(decide),
    )

    assert result["status"] == "review_required"
    assert result["failed_operation_count"] == 0
    assert result["content_integrity"] == "passed"
    assert from_json_file(result["artifacts"]["decision_response"])["provider"]["provider_type"] == "mock-ai"


def test_missing_exact_template_style_blocks_compilation(tmp_path: Path) -> None:
    broken_template = tmp_path / "broken-template"
    shutil.copytree(TEMPLATE, broken_template)
    profile_path = broken_template / "template_profile.json"
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    profile["styles"]["heading.level_6"] = "StyleThatDoesNotExist"
    profile_path.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")

    result = process_document(INPUT, broken_template, tmp_path / "blocked", config=_config(), template_type="docx-bundle")

    assert result["status"] == "blocked"
    assert result["error"]["code"] == "TEMPLATE_STYLE_MISSING"
    assert result["output_docx"] is None

    exit_code = cli_main(
        [
            "validate-template",
            "--template",
            str(broken_template),
            "--template-type",
            "docx-bundle",
            "--template-repository",
            str(tmp_path / "repository"),
        ]
    )
    assert exit_code == 4


def test_second_run_preserves_content_and_semantic_role_sequence(tmp_path: Path) -> None:
    first = process_document(INPUT, TEMPLATE, tmp_path / "first", config=_config(), template_type="docx-bundle")
    second = process_document(first["output_docx"], TEMPLATE, tmp_path / "second", config=_config(), template_type="docx-bundle")

    before = inspect_docx_package(first["output_docx"])
    after = inspect_docx_package(second["output_docx"])
    assert visible_text_hash(first["output_docx"]) == visible_text_hash(second["output_docx"])
    assert {item["part_name"]: item["sha256"] for item in before["media"]} == {
        item["part_name"]: item["sha256"] for item in after["media"]
    }
    count_keys = [
        "paragraph_count",
        "table_count",
        "image_relationship_count",
        "hyperlink_relationship_count",
        "header_part_count",
        "footer_part_count",
        "section_count",
        "field_count",
        "bookmark_count",
    ]
    assert {key: before[key] for key in count_keys} == {key: after[key] for key in count_keys}
    assert first["recognition_summary"] == second["recognition_summary"]
    assert second["failed_operation_count"] == 0


def _normalized_pipeline_snapshot(result: dict) -> dict:
    artifacts = result["artifacts"]
    raw = from_json_file(artifacts["raw_document"])
    evidence = from_json_file(artifacts["rule_evidence"])
    resolved = from_json_file(artifacts["resolved_decisions"])
    tree = from_json_file(artifacts["tree"])
    bindings = from_json_file(artifacts["style_bindings"])
    render = from_json_file(artifacts["render"])
    evidence_roles = {}
    for item in evidence["evidence"]:
        evidence_roles.setdefault(item["source_id"], set()).add(item["supports_role"])
    return {
        "raw_document": [[item["source_ref"]["source_id"], item["raw_type"]] for item in raw["items"]],
        "rule_evidence": {key: sorted(value) for key, value in sorted(evidence_roles.items())},
        "resolved_decisions": [
            [item["source_id"], item["role"], item["level"], item["review_required"]]
            for item in resolved["decisions"]
        ],
        "tree": [
            [item["node_id"], item["semantic_role"], item["parent_id"]]
            for item in tree["nodes"].values()
        ],
        "style_bindings": [
            [item["semantic_role"], item["style_id"]]
            for item in bindings["bindings"]
        ],
        "render": [
            [item["node_id"], [operation["operation"] for operation in item["operations"]]]
            for item in render["nodes"].values()
        ],
    }
