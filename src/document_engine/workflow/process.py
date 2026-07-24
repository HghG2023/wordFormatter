from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from document_engine.contracts.decision import StructureDecisionRequest
from document_engine.contracts.job_manifest import EngineConfig
from document_engine.recognition.providers.base import StructureDecisionProvider
from document_engine.recognition.providers.composite_provider import CompositeDecisionProvider
from document_engine.recognition.providers.file_provider import FileDecisionProvider
from document_engine.recognition.providers.openai_provider import OpenAIProvider
from document_engine.recognition.providers.rule_only import RuleOnlyDecisionProvider
from document_engine.utils.errors import DocumentEngineError
from document_engine.utils.file_utils import timestamped_run_dir
from document_engine.utils.json_io import from_json_file

from .compile import compile_workspace
from .prepare import prepare_document


def process_document(
    input_path: str | Path,
    template: str | Path | None,
    output_root: str | Path,
    *,
    config: EngineConfig | None = None,
    template_type: str = "auto",
    template_repository: str | Path = "template_repository",
    provider: StructureDecisionProvider | None = None,
    provider_config: Dict[str, Any] | None = None,
    decision_response_path: str | Path | None = None,
) -> Dict[str, Any]:
    """Run prepare, provider decision, and replayable compile as one workflow."""

    effective = config or EngineConfig()
    effective.validate()
    workspace = timestamped_run_dir(output_root, input_path)
    prepared = prepare_document(
        input_path,
        template,
        workspace,
        config=effective,
        template_type=template_type,
        template_repository=template_repository,
        require_empty_workspace=True,
    )
    request = StructureDecisionRequest.from_dict(from_json_file(prepared["decision_request"]), validate=True)
    selected = provider or _provider_for(effective, provider_config or {}, decision_response_path)
    response = selected.decide(request)
    return compile_workspace(workspace, response=response)


def _provider_for(
    config: EngineConfig,
    provider_config: Dict[str, Any],
    decision_response_path: str | Path | None,
) -> StructureDecisionProvider:
    if config.recognition_mode == "rules-only":
        return RuleOnlyDecisionProvider()
    if config.recognition_mode == "external-file":
        if decision_response_path is None:
            raise DocumentEngineError("external-file mode requires a decision response path.", code="AI_PROVIDER_UNAVAILABLE", category="provider")
        return FileDecisionProvider(decision_response_path)
    if config.provider_type == "rule-only":
        raise DocumentEngineError(
            "Hybrid mode requires a real semantic provider; rule-only cannot impersonate AI.",
            code="AI_PROVIDER_UNAVAILABLE",
            category="provider",
        )
    if config.provider_type != "openai":
        raise DocumentEngineError(f"Unsupported provider type: {config.provider_type}", code="AI_PROVIDER_UNAVAILABLE", category="provider")
    primary = OpenAIProvider(
        model=provider_config.get("model"),
        timeout=float(provider_config.get("timeout", 60.0)),
        max_retries=int(provider_config.get("max_retries", 2)),
        batch_size=int(provider_config.get("batch_size", 100)),
    )
    if config.recognition_mode == "hybrid-permissive":
        return CompositeDecisionProvider(primary, fallback=RuleOnlyDecisionProvider(), permissive_fallback=True)
    return primary
