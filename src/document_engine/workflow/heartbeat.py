from __future__ import annotations

import threading
import time
from pathlib import Path

from .events import append_workflow_event


class WorkflowHeartbeat:
    """Emit audit heartbeats for an externally enforced workflow budget."""

    def __init__(
        self,
        workspace: str | Path,
        *,
        budget_seconds: int = 500,
        interval_seconds: int = 15,
    ) -> None:
        if budget_seconds <= 0 or interval_seconds <= 0:
            raise ValueError("Workflow heartbeat budget and interval must be positive")
        self.workspace = Path(workspace)
        self.budget_seconds = int(budget_seconds)
        self.interval_seconds = int(interval_seconds)
        self._started_at = 0.0
        self._next_heartbeat = float(self.interval_seconds)
        self._warnings_emitted: set[int] = set()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._started_at = time.monotonic()
        append_workflow_event(self.workspace, {
            "stage": "runner", "event": "budget_started", "status": "started",
            "budget_seconds": self.budget_seconds,
            "heartbeat_interval_seconds": self.interval_seconds,
        })
        self._thread = threading.Thread(target=self._run, name="wordformatter-heartbeat", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._thread is None:
            return
        self._stop.set()
        self._thread.join(timeout=2.0)
        elapsed = max(0.0, time.monotonic() - self._started_at)
        append_workflow_event(self.workspace, {
            "stage": "runner", "event": "budget_stopped", "status": "completed",
            "duration_ms": round(elapsed * 1000, 3),
            "budget_seconds": self.budget_seconds,
        })
        self._thread = None

    def emit_due(self, elapsed_seconds: float) -> None:
        """Emit every heartbeat/warning crossed by the supplied elapsed time."""

        elapsed = max(0.0, float(elapsed_seconds))
        while elapsed >= self._next_heartbeat:
            remaining = max(0.0, self.budget_seconds - self._next_heartbeat)
            append_workflow_event(self.workspace, {
                "stage": "runner", "event": "heartbeat", "status": "running",
                "duration_ms": round(self._next_heartbeat * 1000, 3),
                "budget_seconds": self.budget_seconds,
                "remaining_seconds": round(remaining, 3),
            })
            self._next_heartbeat += self.interval_seconds
        remaining_now = self.budget_seconds - elapsed
        for threshold in (60, 30, 10):
            if remaining_now <= threshold and threshold not in self._warnings_emitted:
                append_workflow_event(self.workspace, {
                    "stage": "runner", "event": "budget_warning", "status": "warning",
                    "duration_ms": round(elapsed * 1000, 3),
                    "budget_seconds": self.budget_seconds,
                    "remaining_seconds": max(0.0, round(remaining_now, 3)),
                    "warning_threshold_seconds": threshold,
                })
                self._warnings_emitted.add(threshold)

    def _run(self) -> None:
        while not self._stop.wait(1.0):
            self.emit_due(time.monotonic() - self._started_at)
