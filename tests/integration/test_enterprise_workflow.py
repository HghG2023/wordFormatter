import json
from pathlib import Path
import shutil

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.shared import Pt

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
from document_engine.template_style.builder import build_template_anchors


ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "examples" / "enterprise" / "input.docx"
TEMPLATE = ROOT / "examples" / "enterprise" / "template_package"
EXPECTED_ROLES = ROOT / "tests" / "fixtures" / "expected_enterprise_roles.json"
EXPECTED_SNAPSHOT = ROOT / "tests" / "fixtures" / "snapshots" / "enterprise_pipeline.json"


def _config() -> EngineConfig:
    return EngineConfig(recognition_mode="rules-only", provider_type="rule-only", strictness="strict")


def _auto_template(path: Path) -> Path:
    document = Document()
    title = document.styles.add_style("AutoDocumentTitle", WD_STYLE_TYPE.PARAGRAPH)
    body = document.styles.add_style("AutoBody", WD_STYLE_TYPE.PARAGRAPH)
    figure = document.styles.add_style("AutoFigure", WD_STYLE_TYPE.PARAGRAPH)
    figure_caption = document.styles.add_style("AutoFigureCaption", WD_STYLE_TYPE.PARAGRAPH)
    table_caption = document.styles.add_style("AutoTableCaption", WD_STYLE_TYPE.PARAGRAPH)
    table_style = document.styles.add_style("AutoTable", WD_STYLE_TYPE.TABLE)
    heading_styles = [document.styles.add_style(f"AutoHeading{level}", WD_STYLE_TYPE.PARAGRAPH) for level in range(1, 7)]
    title.font.size = Pt(24)
    title.font.bold = True
    body.font.size = Pt(11)
    title_paragraph = document.add_paragraph("Enterprise report", style=title)
    title_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for level, style in enumerate(heading_styles, start=1):
        style.font.size = Pt(max(12, 18 - level))
        style.font.bold = True
        number = ".".join("1" for _ in range(level))
        document.add_paragraph(f"{number} Heading level {level}", style=style)
    document.add_paragraph("This is a sufficiently long body paragraph used to identify the enterprise body style.", style=body)
    figure_paragraph = document.add_paragraph(style=figure)
    figure_paragraph._p.append(OxmlElement("w:drawing"))
    document.add_paragraph("Figure 1 Architecture", style=figure_caption)
    document.add_paragraph("Table 1 Metrics", style=table_caption)
    table = document.add_table(rows=1, cols=1)
    table.style = table_style
    table.cell(0, 0).text = "value"
    document.save(path)
    return path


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
    quality = from_json_file(result["artifacts"]["quality_report"])
    assert quality["metrics"]["raw_recognition_results"] == 16
    audit = from_json_file(result["artifacts"]["audit_log"])
    stages = {item.get("stage") for item in audit["entries"]}
    assert {"input", "extract", "features", "rules", "provider", "resolver", "document_tree", "style_binding", "render_tree", "render", "quality"} <= stages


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


def test_template_uid_snapshot_roundtrip_applies_exact_styles(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    template = _auto_template(tmp_path / "auto-template.docx")
    built = build_template_anchors(template, repository_root=repository, force=True)
    assert built["success"] is True
    result = process_document(
        INPUT,
        built["template_uid"],
        tmp_path / "uid-run",
        config=_config(),
        template_type="template-uid",
        template_repository=repository,
    )

    assert result["template_validation"] == "valid"
    assert result["render_summary"]["style_apply_operations"] > 0
    assert result["render_summary"]["bound_style_role_count"] == result["render_summary"]["required_style_role_count"]
    snapshot = from_json_file(Path(result["artifacts"]["run_manifest"]).parent / "template" / "template_snapshot.json")
    assert snapshot["schema_version"] == "template-snapshot-v2"
    assert snapshot["anchor_mapping"] == "style_anchor_mapping.json"
    assert (Path(result["artifacts"]["run_manifest"]).parent / "template" / snapshot["anchor_mapping"]).exists()
    profile = from_json_file(Path(result["artifacts"]["run_manifest"]).parent / "template" / "template_profile.json")
    assert profile["styles"]
    assert all("," not in value for value in profile["styles"].values())
    document = Document(result["output_docx"])
    assert document.paragraphs[0].style.style_id == "AutoDocumentTitle"
    assert document.tables[0].style.style_id == "AutoTable"


def test_single_formatted_docx_can_be_used_directly_as_the_template(tmp_path: Path) -> None:
    template = tmp_path / "formatted-template.docx"
    template_document = Document()
    heading_style = template_document.styles.add_style("ActuallyUsedHeading", WD_STYLE_TYPE.PARAGRAPH)
    body_style = template_document.styles.add_style("ActuallyUsedBody", WD_STYLE_TYPE.PARAGRAPH)
    template_document.styles.add_style("UnusedDecoyStyle", WD_STYLE_TYPE.PARAGRAPH)
    template_document.add_paragraph("1范围", style=heading_style)
    for index in range(12):
        template_document.add_paragraph(f"这是已经排版完成的正文示例段落 {index}，用于确定实际正文样式。", style=body_style)
    template_document.save(template)

    source = tmp_path / "unformatted.docx"
    source_document = Document()
    source_document.add_paragraph("1范围")
    source_document.add_paragraph("这是需要按照模板重新排版的正文内容，而且长度足以被识别为正文段落。")
    source_document.save(source)

    result = process_document(
        source,
        template,
        tmp_path / "direct-template-run",
        config=_config(),
        template_repository=tmp_path / "repository",
    )

    assert result["status"] == "passed"
    assert result["template_source"]["source_type"] == "docx-template"
    optional_layout = {
        item["feature"]: item["requested"]
        for item in result["capability_report"]["features"]
        if item["feature"].startswith("layout.")
    }
    assert optional_layout and not any(optional_layout.values())
    output = Document(result["output_docx"])
    assert output.paragraphs[0].style.style_id == "ActuallyUsedHeading"
    assert output.paragraphs[1].style.style_id == "ActuallyUsedBody"
    bindings = from_json_file(result["artifacts"]["style_bindings"])
    assert {item["binding_source"] for item in bindings["bindings"]} == {"actual_content_anchor"}


def test_v1_snapshot_with_complete_profile_remains_replayable(tmp_path: Path) -> None:
    workspace = tmp_path / "legacy-snapshot"
    prepared = prepare_document(INPUT, TEMPLATE, workspace, config=_config(), template_type="docx-bundle")
    snapshot_path = workspace / "template" / "template_snapshot.json"
    snapshot = from_json_file(snapshot_path)
    snapshot["schema_version"] = "template-snapshot-v1"
    snapshot.pop("anchor_mapping", None)
    to_json_file(snapshot, snapshot_path)
    request = StructureDecisionRequest.from_dict(from_json_file(prepared["decision_request"]))
    response = RuleOnlyDecisionProvider().decide(request)

    result = compile_workspace(workspace, response=response)

    assert result["template_validation"] == "valid"
    assert result["render_summary"]["style_apply_operations"] > 0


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


def test_actual_template_content_anchor_overrides_a_stale_profile_style(tmp_path: Path) -> None:
    broken_template = tmp_path / "broken-template-permissive"
    shutil.copytree(TEMPLATE, broken_template)
    profile_path = broken_template / "template_profile.json"
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    profile["styles"]["paragraph.normal"] = "StyleThatDoesNotExist"
    profile_path.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    config = EngineConfig(recognition_mode="rules-only", provider_type="rule-only", strictness="permissive")

    result = process_document(INPUT, broken_template, tmp_path / "blocked-permissive", config=config, template_type="docx-bundle")

    assert result["status"] == "review_required"
    bindings = from_json_file(result["artifacts"]["style_bindings"])
    body = next(item for item in bindings["bindings"] if item["semantic_role"] == "paragraph.normal")
    assert body["style_id"] == "CorpBody"
    assert body["binding_source"] == "actual_content_anchor"


def test_strict_mode_blocks_requested_profile_features_without_an_executor(tmp_path: Path) -> None:
    unsupported_template = tmp_path / "unsupported-template"
    shutil.copytree(TEMPLATE, unsupported_template)
    profile_path = unsupported_template / "template_profile.json"
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    profile["header_footer"] = {"enabled": True, "source": "template_docx"}
    profile_path.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")

    result = process_document(
        INPUT,
        unsupported_template,
        tmp_path / "unsupported-run",
        config=_config(),
        template_type="docx-bundle",
        template_repository=tmp_path / "repository",
    )

    assert result["status"] == "blocked"
    assert result["error"]["code"] == "UNSUPPORTED_PROFILE_FEATURE"
    assert result["error"]["details"]["features"] == ["header_footer"]
    assert result["output_docx"] is None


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
