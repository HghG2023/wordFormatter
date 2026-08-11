from __future__ import annotations

import json
from pathlib import Path

from document_engine.workflow.heartbeat import WorkflowHeartbeat


def _events(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_workflow_heartbeat_emits_intervals_and_budget_warnings(tmp_path: Path) -> None:
    heartbeat = WorkflowHeartbeat(tmp_path, budget_seconds=80, interval_seconds=15)

    heartbeat.emit_due(20)
    heartbeat.emit_due(51)
    heartbeat.emit_due(71)

    events = _events(tmp_path / "workflow_events.jsonl")
    assert [item["duration_ms"] for item in events if item["event"] == "heartbeat"] == [
        15000.0, 30000.0, 45000.0, 60000.0,
    ]
    assert [item["warning_threshold_seconds"] for item in events if item["event"] == "budget_warning"] == [
        60, 30, 10,
    ]


def test_workflow_heartbeat_start_stop_is_non_blocking(tmp_path: Path) -> None:
    heartbeat = WorkflowHeartbeat(tmp_path)
    heartbeat.start()
    heartbeat.stop()

    events = _events(tmp_path / "workflow_events.jsonl")
    assert events[0]["event"] == "budget_started"
    assert events[-1]["event"] == "budget_stopped"
