from __future__ import annotations

import json
from pathlib import Path

from document_engine.contracts.decision import StructureDecisionRequest, StructureDecisionResponse
from document_engine.utils.errors import DecisionContractError


MAX_DECISION_FILE_BYTES = 10 * 1024 * 1024


class FileDecisionProvider:
    """Replay an external human, Agent, or offline-model decision file."""

    provider_type = "external-file"

    def __init__(self, path: str | Path, max_bytes: int = MAX_DECISION_FILE_BYTES) -> None:
        self.path = Path(path)
        self.max_bytes = max_bytes

    def decide(self, request: StructureDecisionRequest) -> StructureDecisionResponse:
        request.validate()
        if not self.path.exists() or not self.path.is_file():
            raise DecisionContractError("Decision response file does not exist.", details={"path": str(self.path)})
        if self.path.stat().st_size > self.max_bytes:
            raise DecisionContractError("Decision response file exceeds the configured size limit.")
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise DecisionContractError("Decision response file is not valid UTF-8 JSON.") from exc
        return StructureDecisionResponse.from_dict(payload, request=request, validate=True)
