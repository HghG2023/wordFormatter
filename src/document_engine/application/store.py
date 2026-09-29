from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .contracts import utc_now


class JobStore:
    """Small local SQLite state store with append-only decisions and events."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    owner_session TEXT NOT NULL,
                    spec_json TEXT NOT NULL,
                    workspace TEXT NOT NULL,
                    pipeline_status TEXT NOT NULL,
                    release_status TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    plan_revision INTEGER NOT NULL DEFAULT 1,
                    plan_hash TEXT,
                    output_docx TEXT,
                    gate_json TEXT NOT NULL DEFAULT '{}',
                    error_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reviews (
                    review_id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL REFERENCES jobs(job_id),
                    item_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS review_decisions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL REFERENCES jobs(job_id),
                    review_id TEXT NOT NULL REFERENCES reviews(review_id),
                    decision_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS feedback (
                    feedback_id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL REFERENCES jobs(job_id),
                    record_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS approvals (
                    approval_id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL REFERENCES jobs(job_id),
                    approval_json TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL REFERENCES jobs(job_id),
                    event_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    def insert_job(self, payload: dict[str, Any]) -> None:
        now = utc_now()
        with self.connection() as db:
            db.execute(
                "INSERT INTO jobs(job_id,owner_session,spec_json,workspace,pipeline_status,release_status,stage,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    payload["job_id"], payload["owner_session"], _json(payload["spec"]), payload["workspace"],
                    payload.get("pipeline_status", "review_required"), payload.get("release_status", "not_ready"),
                    payload.get("stage", "created"), now, now,
                ),
            )

    def get_job(self, job_id: str, *, owner_session: str | None = None) -> dict[str, Any]:
        with self.connection() as db:
            row = db.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        if row is None or (owner_session is not None and row["owner_session"] != owner_session):
            raise KeyError(job_id)
        result = dict(row)
        result["spec"] = json.loads(result.pop("spec_json"))
        result["gates"] = json.loads(result.pop("gate_json") or "{}")
        result["error"] = json.loads(result.pop("error_json")) if result.get("error_json") else None
        result.pop("error_json", None)
        return result

    def update_job(self, job_id: str, **changes: Any) -> None:
        allowed = {
            "spec_json", "pipeline_status", "release_status", "stage", "plan_revision", "plan_hash",
            "output_docx", "gate_json", "error_json",
        }
        values: dict[str, Any] = {}
        for key, value in changes.items():
            if key not in allowed:
                raise ValueError(f"Unsupported job field: {key}")
            if key.endswith("_json") and value is not None and not isinstance(value, str):
                value = _json(value)
            values[key] = value
        values["updated_at"] = utc_now()
        assignments = ",".join(f"{key}=?" for key in values)
        with self.connection() as db:
            db.execute(f"UPDATE jobs SET {assignments} WHERE job_id=?", (*values.values(), job_id))

    def replace_reviews(self, job_id: str, items: list[dict[str, Any]]) -> None:
        with self.connection() as db:
            db.execute("UPDATE reviews SET status='superseded' WHERE job_id=? AND status='pending'", (job_id,))
            for item in items:
                db.execute(
                    "INSERT INTO reviews(review_id,job_id,item_json,status,created_at) VALUES(?,?,?,?,?)",
                    (item["review_id"], job_id, _json(item), item.get("status", "pending"), utc_now()),
                )

    def add_reviews(self, job_id: str, items: list[dict[str, Any]]) -> None:
        with self.connection() as db:
            for item in items:
                db.execute(
                    "INSERT OR IGNORE INTO reviews(review_id,job_id,item_json,status,created_at) VALUES(?,?,?,?,?)",
                    (item["review_id"], job_id, _json(item), item.get("status", "pending"), utc_now()),
                )

    def list_reviews(self, job_id: str) -> list[dict[str, Any]]:
        with self.connection() as db:
            rows = db.execute("SELECT item_json,status FROM reviews WHERE job_id=? ORDER BY created_at,review_id", (job_id,)).fetchall()
        result = []
        for row in rows:
            item = json.loads(row["item_json"])
            item["status"] = row["status"]
            result.append(item)
        return result

    def get_review(self, job_id: str, review_id: str) -> dict[str, Any]:
        with self.connection() as db:
            row = db.execute("SELECT item_json,status FROM reviews WHERE job_id=? AND review_id=?", (job_id, review_id)).fetchone()
        if row is None:
            raise KeyError(review_id)
        item = json.loads(row["item_json"])
        item["status"] = row["status"]
        return item

    def append_decision(self, job_id: str, review_id: str, decision: dict[str, Any], *, status: str) -> None:
        with self.connection() as db:
            db.execute(
                "INSERT INTO review_decisions(job_id,review_id,decision_json,created_at) VALUES(?,?,?,?)",
                (job_id, review_id, _json(decision), utc_now()),
            )
            db.execute("UPDATE reviews SET status=? WHERE job_id=? AND review_id=?", (status, job_id, review_id))

    def latest_decisions(self, job_id: str) -> dict[str, dict[str, Any]]:
        with self.connection() as db:
            rows = db.execute(
                "SELECT review_id,decision_json FROM review_decisions WHERE job_id=? ORDER BY id", (job_id,)
            ).fetchall()
        return {row["review_id"]: json.loads(row["decision_json"]) for row in rows}

    def decision_history(self, job_id: str) -> list[dict[str, Any]]:
        with self.connection() as db:
            rows = db.execute("SELECT decision_json FROM review_decisions WHERE job_id=? ORDER BY id", (job_id,)).fetchall()
        return [json.loads(row["decision_json"]) for row in rows]

    def add_feedback(self, job_id: str, record: dict[str, Any]) -> None:
        with self.connection() as db:
            db.execute(
                "INSERT INTO feedback(feedback_id,job_id,record_json,created_at) VALUES(?,?,?,?)",
                (record["feedback_id"], job_id, _json(record), utc_now()),
            )

    def list_feedback(self, job_id: str) -> list[dict[str, Any]]:
        with self.connection() as db:
            rows = db.execute("SELECT record_json FROM feedback WHERE job_id=? ORDER BY created_at", (job_id,)).fetchall()
        return [json.loads(row["record_json"]) for row in rows]

    def add_approval(self, job_id: str, approval: dict[str, Any]) -> None:
        with self.connection() as db:
            db.execute("UPDATE approvals SET active=0 WHERE job_id=?", (job_id,))
            db.execute(
                "INSERT INTO approvals(approval_id,job_id,approval_json,active,created_at) VALUES(?,?,?,?,?)",
                (approval["approval_id"], job_id, _json(approval), 1, utc_now()),
            )

    def active_approval(self, job_id: str) -> dict[str, Any] | None:
        with self.connection() as db:
            row = db.execute("SELECT approval_json FROM approvals WHERE job_id=? AND active=1 ORDER BY created_at DESC LIMIT 1", (job_id,)).fetchone()
        return json.loads(row["approval_json"]) if row else None

    def invalidate_approvals(self, job_id: str) -> None:
        with self.connection() as db:
            db.execute("UPDATE approvals SET active=0 WHERE job_id=?", (job_id,))

    def append_event(self, job_id: str, event: dict[str, Any]) -> int:
        payload = {"timestamp": utc_now(), **event}
        with self.connection() as db:
            cursor = db.execute(
                "INSERT INTO events(job_id,event_json,created_at) VALUES(?,?,?)", (job_id, _json(payload), payload["timestamp"])
            )
            return int(cursor.lastrowid)

    def events_after(self, job_id: str, sequence: int = 0) -> list[dict[str, Any]]:
        with self.connection() as db:
            rows = db.execute(
                "SELECT sequence,event_json FROM events WHERE job_id=? AND sequence>? ORDER BY sequence", (job_id, sequence)
            ).fetchall()
        result = []
        for row in rows:
            event = json.loads(row["event_json"])
            event["sequence"] = row["sequence"]
            result.append(event)
        return result


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
