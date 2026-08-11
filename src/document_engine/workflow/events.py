from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from document_engine.utils.redaction import redact_payload


EVENT_KEYS = (
    "timestamp", "run_id", "stage", "event", "status", "duration_ms",
    "batch_index", "batch_total", "block_count", "request_bytes", "response_bytes",
    "provider", "model", "api_style", "thinking_mode", "retry_index",
    "intent_id", "operation_id", "source_ids", "error_type", "error_code",
    "artifact_path", "artifact_sha256",
)
_EVENT_WRITE_LOCK = threading.Lock()


def append_workflow_event(workspace: str | Path, entry: Dict[str, Any]) -> None:
    root = Path(workspace)
    payload = {key: None for key in EVENT_KEYS}
    payload.update(redact_payload(entry))
    payload["timestamp"] = str(payload.get("timestamp") or datetime.now(timezone.utc).isoformat())
    payload["run_id"] = root.name
    path = root / "workflow_events.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with _EVENT_WRITE_LOCK:
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
