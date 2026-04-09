from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .schemas import CronJobCreate, CronJobUpdate


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row

    def initialize(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                PRAGMA journal_mode=WAL;

                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(id)
                );

                CREATE TABLE IF NOT EXISTS tool_calls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    message_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    arguments_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    finished_at TEXT NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(id),
                    FOREIGN KEY (message_id) REFERENCES messages(id)
                );

                CREATE TABLE IF NOT EXISTS cron_jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    schedule_type TEXT NOT NULL,
                    schedule_expr TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    next_run_at TEXT,
                    last_run_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS job_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id INTEGER NOT NULL,
                    trigger_source TEXT NOT NULL,
                    status TEXT NOT NULL,
                    output TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (job_id) REFERENCES cron_jobs(id)
                );

                CREATE TABLE IF NOT EXISTS print_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL,
                    backend TEXT NOT NULL DEFAULT 'unknown',
                    status TEXT NOT NULL DEFAULT 'completed',
                    detail TEXT,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    finished_at TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS runtime_messages (
                    session_id TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    PRIMARY KEY (session_id, seq),
                    FOREIGN KEY (session_id) REFERENCES sessions(id)
                );

                CREATE TABLE IF NOT EXISTS timeline_captures (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_type TEXT NOT NULL,
                    storage_path TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    captured_at TEXT NOT NULL,
                    width INTEGER,
                    height INTEGER,
                    sha256 TEXT NOT NULL,
                    source_meta_json TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL,
                    error_message TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS analysis_batches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    start_at TEXT NOT NULL,
                    end_at TEXT NOT NULL,
                    capture_count INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    skip_reason TEXT,
                    error_message TEXT,
                    observation_run_started_at TEXT,
                    observation_run_finished_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS batch_captures (
                    batch_id INTEGER NOT NULL,
                    capture_id INTEGER NOT NULL,
                    seq INTEGER NOT NULL,
                    PRIMARY KEY (batch_id, capture_id),
                    FOREIGN KEY (batch_id) REFERENCES analysis_batches(id),
                    FOREIGN KEY (capture_id) REFERENCES timeline_captures(id)
                );

                CREATE TABLE IF NOT EXISTS observations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id INTEGER NOT NULL,
                    start_at TEXT NOT NULL,
                    end_at TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    confidence REAL,
                    raw_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (batch_id) REFERENCES analysis_batches(id)
                );

                CREATE TABLE IF NOT EXISTS timeline_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trigger_batch_id INTEGER NOT NULL,
                    window_start_at TEXT NOT NULL,
                    window_end_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    finished_at TEXT,
                    FOREIGN KEY (trigger_batch_id) REFERENCES analysis_batches(id)
                );

                CREATE TABLE IF NOT EXISTS timeline_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    start_at TEXT NOT NULL,
                    end_at TEXT NOT NULL,
                    title TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    category TEXT NOT NULL,
                    confidence REAL,
                    source_window_start_at TEXT NOT NULL,
                    source_window_end_at TEXT NOT NULL,
                    is_deleted INTEGER NOT NULL DEFAULT 0,
                    superseded_by_run_id INTEGER,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (superseded_by_run_id) REFERENCES timeline_runs(id)
                );

                CREATE TABLE IF NOT EXISTS timeline_entry_observations (
                    timeline_entry_id INTEGER NOT NULL,
                    observation_id INTEGER NOT NULL,
                    PRIMARY KEY (timeline_entry_id, observation_id),
                    FOREIGN KEY (timeline_entry_id) REFERENCES timeline_entries(id),
                    FOREIGN KEY (observation_id) REFERENCES observations(id)
                );
                """
            )
            self._ensure_print_logs_schema_locked()
            self._ensure_job_runs_schema_locked()
            self._conn.commit()

    def _ensure_print_logs_schema_locked(self) -> None:
        existing_columns = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(print_logs)").fetchall()
        }
        migrations = [
            ("backend", "ALTER TABLE print_logs ADD COLUMN backend TEXT NOT NULL DEFAULT 'unknown'"),
            ("status", "ALTER TABLE print_logs ADD COLUMN status TEXT NOT NULL DEFAULT 'completed'"),
            ("detail", "ALTER TABLE print_logs ADD COLUMN detail TEXT"),
            ("error_message", "ALTER TABLE print_logs ADD COLUMN error_message TEXT"),
            ("finished_at", "ALTER TABLE print_logs ADD COLUMN finished_at TEXT NOT NULL DEFAULT ''"),
        ]
        for column_name, sql in migrations:
            if column_name not in existing_columns:
                try:
                    self._conn.execute(sql)
                except sqlite3.OperationalError as exc:
                    if "duplicate column name" not in str(exc).lower():
                        raise
        self._conn.execute(
            "UPDATE print_logs SET finished_at = created_at WHERE finished_at = '' OR finished_at IS NULL"
        )

    def _ensure_job_runs_schema_locked(self) -> None:
        existing_columns = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(job_runs)").fetchall()
        }
        migrations = [
            ("session_id", "ALTER TABLE job_runs ADD COLUMN session_id TEXT"),
            ("user_message_id", "ALTER TABLE job_runs ADD COLUMN user_message_id INTEGER"),
            ("assistant_message_id", "ALTER TABLE job_runs ADD COLUMN assistant_message_id INTEGER"),
        ]
        for column_name, sql in migrations:
            if column_name not in existing_columns:
                try:
                    self._conn.execute(sql)
                except sqlite3.OperationalError as exc:
                    if "duplicate column name" not in str(exc).lower():
                        raise

    def _row_to_dict(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        return {key: row[key] for key in row.keys()}

    def get_or_create_session(self, session_id: str | None, title_hint: str) -> dict[str, Any]:
        with self._lock:
            if session_id:
                row = self._conn.execute(
                    "SELECT id, title, created_at, updated_at FROM sessions WHERE id = ?",
                    (session_id,),
                ).fetchone()
                if row:
                    return self._row_to_dict(row) or {}

            created_at = utc_now()
            new_id = session_id or str(uuid.uuid4())
            title = title_hint[:80]
            self._conn.execute(
                "INSERT INTO sessions (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (new_id, title, created_at, created_at),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT id, title, created_at, updated_at FROM sessions WHERE id = ?",
                (new_id,),
            ).fetchone()
            return self._row_to_dict(row) or {}

    def touch_session(self, session_id: str, title_hint: str | None = None) -> None:
        with self._lock:
            now = utc_now()
            if title_hint:
                self._conn.execute(
                    "UPDATE sessions SET title = COALESCE(title, ?), updated_at = ? WHERE id = ?",
                    (title_hint[:80], now, session_id),
                )
            else:
                self._conn.execute(
                    "UPDATE sessions SET updated_at = ? WHERE id = ?",
                    (now, session_id),
                )
            self._conn.commit()

    def add_message(self, session_id: str, role: str, content: str) -> dict[str, Any]:
        with self._lock:
            created_at = utc_now()
            cursor = self._conn.execute(
                "INSERT INTO messages (session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                (session_id, role, content, created_at),
            )
            self._conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (created_at, session_id),
            )
            self._conn.commit()
            return {
                "id": cursor.lastrowid,
                "session_id": session_id,
                "role": role,
                "content": content,
                "created_at": created_at,
            }

    def add_tool_call(
        self,
        session_id: str,
        message_id: int,
        name: str,
        arguments: str,
        status: str,
        result: str,
        created_at: str,
        finished_at: str,
    ) -> dict[str, Any]:
        with self._lock:
            cursor = self._conn.execute(
                """
                INSERT INTO tool_calls (
                    session_id, message_id, name, arguments_json, status, result_json, created_at, finished_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (session_id, message_id, name, arguments, status, result, created_at, finished_at),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM tool_calls WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
            return self._row_to_dict(row) or {}

    def list_sessions(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT
                    s.id,
                    s.title,
                    s.created_at,
                    s.updated_at,
                    COUNT(m.id) AS message_count,
                    MAX(m.created_at) AS last_message_at,
                    (
                        SELECT content
                        FROM messages m2
                        WHERE m2.session_id = s.id
                        ORDER BY m2.id DESC
                        LIMIT 1
                    ) AS last_message
                FROM sessions s
                LEFT JOIN messages m ON m.session_id = s.id
                GROUP BY s.id
                ORDER BY COALESCE(last_message_at, s.updated_at) DESC
                """
            ).fetchall()
            return [self._row_to_dict(row) or {} for row in rows]

    def get_session_summary(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT
                    s.id,
                    s.title,
                    s.created_at,
                    s.updated_at,
                    COUNT(m.id) AS message_count,
                    (
                        SELECT content
                        FROM messages m2
                        WHERE m2.session_id = s.id
                        ORDER BY m2.id DESC
                        LIMIT 1
                    ) AS last_message
                FROM sessions s
                LEFT JOIN messages m ON m.session_id = s.id
                WHERE s.id = ?
                GROUP BY s.id
                """,
                (session_id,),
            ).fetchone()
            return self._row_to_dict(row)

    def list_messages(self, session_id: str) -> list[dict[str, Any]]:
        with self._lock:
            messages = [
                self._row_to_dict(row) or {}
                for row in self._conn.execute(
                    "SELECT * FROM messages WHERE session_id = ? ORDER BY id ASC",
                    (session_id,),
                ).fetchall()
            ]
            tools_by_message: dict[int, list[dict[str, Any]]] = {}
            tool_rows = self._conn.execute(
                "SELECT * FROM tool_calls WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
            for row in tool_rows:
                item = self._row_to_dict(row) or {}
                tools_by_message.setdefault(item["message_id"], []).append(item)
            for message in messages:
                message["tool_calls"] = tools_by_message.get(message["id"], [])
            return messages

    def list_recent_tool_calls(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM tool_calls ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [self._row_to_dict(row) or {} for row in rows]

    def create_print_log(
        self,
        *,
        content: str,
        backend: str,
        status: str,
        detail: str | None = None,
        error_message: str | None = None,
        created_at: str | None = None,
        finished_at: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            self._ensure_print_logs_schema_locked()
            created = created_at or utc_now()
            finished = finished_at or created
            cursor = self._conn.execute(
                """
                INSERT INTO print_logs (
                    content, backend, status, detail, error_message, created_at, finished_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (content, backend, status, detail, error_message, created, finished),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM print_logs WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
            return self._row_to_dict(row) or {}

    def list_print_logs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM print_logs ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [self._row_to_dict(row) or {} for row in rows]

    def create_cron_job(self, payload: CronJobCreate, next_run_at: str | None) -> dict[str, Any]:
        with self._lock:
            now = utc_now()
            cursor = self._conn.execute(
                """
                INSERT INTO cron_jobs (
                    name, schedule_type, schedule_expr, prompt, enabled, next_run_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.name,
                    payload.schedule_type,
                    payload.schedule_expr,
                    payload.prompt,
                    1 if payload.enabled else 0,
                    next_run_at,
                    now,
                    now,
                ),
            )
            self._conn.commit()
            return self.get_cron_job(int(cursor.lastrowid)) or {}

    def update_cron_job(
        self,
        job_id: int,
        payload: CronJobUpdate,
        next_run_at: str | None,
    ) -> dict[str, Any] | None:
        existing = self.get_cron_job(job_id)
        if not existing:
            return None
        with self._lock:
            now = utc_now()
            self._conn.execute(
                """
                UPDATE cron_jobs
                SET name = ?, schedule_type = ?, schedule_expr = ?, prompt = ?, enabled = ?, next_run_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    payload.name if payload.name is not None else existing["name"],
                    payload.schedule_type if payload.schedule_type is not None else existing["schedule_type"],
                    payload.schedule_expr if payload.schedule_expr is not None else existing["schedule_expr"],
                    payload.prompt if payload.prompt is not None else existing["prompt"],
                    int(payload.enabled) if payload.enabled is not None else existing["enabled"],
                    next_run_at,
                    now,
                    job_id,
                ),
            )
            self._conn.commit()
        return self.get_cron_job(job_id)

    def delete_cron_job(self, job_id: int) -> bool:
        with self._lock:
            cursor = self._conn.execute("DELETE FROM cron_jobs WHERE id = ?", (job_id,))
            self._conn.commit()
            return cursor.rowcount > 0

    def list_cron_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM cron_jobs ORDER BY id DESC"
            ).fetchall()
            return [self._row_to_dict(row) or {} for row in rows]

    def get_cron_job(self, job_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM cron_jobs WHERE id = ?",
                (job_id,),
            ).fetchone()
            return self._row_to_dict(row)

    def list_due_cron_jobs(self, now_iso: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM cron_jobs
                WHERE enabled = 1 AND next_run_at IS NOT NULL AND next_run_at <= ?
                ORDER BY next_run_at ASC
                """,
                (now_iso,),
            ).fetchall()
            return [self._row_to_dict(row) or {} for row in rows]

    def mark_job_run(self, job_id: int, next_run_at: str | None) -> None:
        with self._lock:
            now = utc_now()
            self._conn.execute(
                "UPDATE cron_jobs SET last_run_at = ?, next_run_at = ?, updated_at = ? WHERE id = ?",
                (now, next_run_at, now, job_id),
            )
            self._conn.commit()

    def add_job_run(
        self,
        job_id: int,
        trigger_source: str,
        status: str,
        output: str,
        *,
        session_id: str | None = None,
        user_message_id: int | None = None,
        assistant_message_id: int | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            created_at = utc_now()
            cursor = self._conn.execute(
                """
                INSERT INTO job_runs (
                    job_id, trigger_source, status, output, created_at, session_id, user_message_id, assistant_message_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (job_id, trigger_source, status, output, created_at, session_id, user_message_id, assistant_message_id),
            )
            self._conn.commit()
            return self.get_job_run(int(cursor.lastrowid)) or {}

    def get_job_run(self, run_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT
                    jr.*,
                    COALESCE(cj.name, '[deleted cron job]') AS job_name
                FROM job_runs jr
                LEFT JOIN cron_jobs cj ON cj.id = jr.job_id
                WHERE jr.id = ?
                """,
                (run_id,),
            ).fetchone()
            return self._row_to_dict(row)

    def list_job_runs(self, limit: int = 20, job_id: int | None = None) -> list[dict[str, Any]]:
        with self._lock:
            sql = [
                """
                SELECT
                    jr.*,
                    COALESCE(cj.name, '[deleted cron job]') AS job_name
                FROM job_runs jr
                LEFT JOIN cron_jobs cj ON cj.id = jr.job_id
                """
            ]
            params: list[Any] = []
            if job_id is not None:
                sql.append("WHERE jr.job_id = ?")
                params.append(job_id)
            sql.append("ORDER BY jr.id DESC LIMIT ?")
            params.append(limit)
            rows = self._conn.execute(" ".join(sql), params).fetchall()
            return [self._row_to_dict(row) or {} for row in rows]

    def get_message_history_for_runtime(self, session_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT role, content FROM messages WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
            return [self._row_to_dict(row) or {} for row in rows]

    def save_runtime_messages(self, session_id: str, messages: list[dict[str, Any]]) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM runtime_messages WHERE session_id = ?", (session_id,))
            for index, message in enumerate(messages):
                role = str(message.get("role") or "assistant")
                self._conn.execute(
                    """
                    INSERT INTO runtime_messages (session_id, seq, role, payload_json)
                    VALUES (?, ?, ?, ?)
                    """,
                    (session_id, index, role, json.dumps(message, ensure_ascii=False)),
                )
            self._conn.commit()

    def get_runtime_messages(self, session_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT payload_json
                FROM runtime_messages
                WHERE session_id = ?
                ORDER BY seq ASC
                """,
                (session_id,),
            ).fetchall()
            return [json.loads(row["payload_json"]) for row in rows]

    def get_dashboard_today(self) -> dict[str, Any]:
        with self._lock:
            day_prefix = datetime.now(UTC).date().isoformat()
            message_count = self._conn.execute(
                "SELECT COUNT(*) FROM messages WHERE created_at LIKE ?",
                (f"{day_prefix}%",),
            ).fetchone()[0]
            tool_count = self._conn.execute(
                "SELECT COUNT(*) FROM tool_calls WHERE created_at LIKE ?",
                (f"{day_prefix}%",),
            ).fetchone()[0]
            job_count = self._conn.execute(
                "SELECT COUNT(*) FROM job_runs WHERE created_at LIKE ?",
                (f"{day_prefix}%",),
            ).fetchone()[0]

            items: list[dict[str, Any]] = []
            recent_messages = self._conn.execute(
                """
                SELECT role, content, created_at
                FROM messages
                WHERE created_at LIKE ?
                ORDER BY id DESC
                LIMIT 8
                """,
                (f"{day_prefix}%",),
            ).fetchall()
            for row in recent_messages:
                title = "Assistant 回复" if row["role"] == "assistant" else "用户发起聊天"
                items.append(
                    {
                        "type": "message",
                        "title": title,
                        "summary": row["content"][:140],
                        "created_at": row["created_at"],
                    }
                )

            recent_tools = self._conn.execute(
                """
                SELECT name, status, created_at
                FROM tool_calls
                WHERE created_at LIKE ?
                ORDER BY id DESC
                LIMIT 8
                """,
                (f"{day_prefix}%",),
            ).fetchall()
            for row in recent_tools:
                items.append(
                    {
                        "type": "tool",
                        "title": f"工具调用 {row['name']}",
                        "summary": f"状态: {row['status']}",
                        "created_at": row["created_at"],
                    }
                )

            recent_jobs = self._conn.execute(
                """
                SELECT job_id, status, output, created_at
                FROM job_runs
                WHERE created_at LIKE ?
                ORDER BY id DESC
                LIMIT 8
                """,
                (f"{day_prefix}%",),
            ).fetchall()
            for row in recent_jobs:
                items.append(
                    {
                        "type": "cron",
                        "title": f"Cron 任务 #{row['job_id']}",
                        "summary": row["output"][:140],
                        "created_at": row["created_at"],
                    }
                )

            items.sort(key=lambda item: item["created_at"], reverse=True)
            timeline = items[:12]
            return {
                "today": day_prefix,
                "counts": {
                    "messages": int(message_count),
                    "tool_calls": int(tool_count),
                    "job_runs": int(job_count),
                },
                "recent_activity": timeline[:8],
                "timeline": timeline,
            }

    def create_timeline_capture(
        self,
        *,
        source_type: str,
        storage_path: str,
        mime_type: str,
        captured_at: str,
        sha256: str,
        width: int | None,
        height: int | None,
        source_meta: dict[str, Any],
        status: str = "captured",
        error_message: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            created_at = utc_now()
            cursor = self._conn.execute(
                """
                INSERT INTO timeline_captures (
                    source_type, storage_path, mime_type, captured_at, width, height, sha256,
                    source_meta_json, status, error_message, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_type,
                    storage_path,
                    mime_type,
                    captured_at,
                    width,
                    height,
                    sha256,
                    json.dumps(source_meta, ensure_ascii=False),
                    status,
                    error_message,
                    created_at,
                ),
            )
            self._conn.commit()
            return self.get_timeline_capture(int(cursor.lastrowid)) or {}

    def get_timeline_capture(self, capture_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM timeline_captures WHERE id = ?",
                (capture_id,),
            ).fetchone()
            return self._timeline_capture_row(row)

    def _timeline_capture_row(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        item = self._row_to_dict(row)
        if item is None:
            return None
        item["source_meta"] = json.loads(item.pop("source_meta_json") or "{}")
        return item

    def _observation_row(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        item = self._row_to_dict(row)
        if item is None:
            return None
        item["raw_json"] = json.loads(item["raw_json"]) if item.get("raw_json") else {}
        return item

    def list_timeline_captures(
        self,
        *,
        date_value: str | None = None,
        unbatched_only: bool = False,
        limit: int | None = None,
        descending: bool = False,
    ) -> list[dict[str, Any]]:
        with self._lock:
            sql = [
                "SELECT c.* FROM timeline_captures c",
            ]
            params: list[Any] = []
            conditions = []
            if unbatched_only:
                sql.append("LEFT JOIN batch_captures bc ON bc.capture_id = c.id")
                conditions.append("bc.capture_id IS NULL")
            if date_value:
                conditions.append("c.captured_at LIKE ?")
                params.append(f"{date_value}%")
            if conditions:
                sql.append("WHERE " + " AND ".join(conditions))
            order = "DESC" if descending else "ASC"
            sql.append(f"ORDER BY c.captured_at {order}, c.id {order}")
            if limit is not None:
                sql.append("LIMIT ?")
                params.append(limit)
            rows = self._conn.execute(" ".join(sql), params).fetchall()
            return [self._timeline_capture_row(row) or {} for row in rows]

    def get_capture_batch(self, capture_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT ab.*
                FROM batch_captures bc
                JOIN analysis_batches ab ON ab.id = bc.batch_id
                WHERE bc.capture_id = ?
                ORDER BY ab.start_at DESC, ab.id DESC
                LIMIT 1
                """,
                (capture_id,),
            ).fetchone()
            return self._row_to_dict(row)

    def create_analysis_batch(
        self,
        *,
        start_at: str,
        end_at: str,
        capture_ids: list[int],
        status: str,
        skip_reason: str | None = None,
        error_message: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            now = utc_now()
            cursor = self._conn.execute(
                """
                INSERT INTO analysis_batches (
                    start_at, end_at, capture_count, status, skip_reason, error_message,
                    observation_run_started_at, observation_run_finished_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?)
                """,
                (
                    start_at,
                    end_at,
                    len(capture_ids),
                    status,
                    skip_reason,
                    error_message,
                    now,
                    now,
                ),
            )
            batch_id = int(cursor.lastrowid)
            for index, capture_id in enumerate(capture_ids):
                self._conn.execute(
                    """
                    INSERT INTO batch_captures (batch_id, capture_id, seq)
                    VALUES (?, ?, ?)
                    """,
                    (batch_id, capture_id, index),
                )
            self._conn.commit()
            return self.get_analysis_batch(batch_id) or {}

    def get_analysis_batch(self, batch_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM analysis_batches WHERE id = ?",
                (batch_id,),
            ).fetchone()
            return self._row_to_dict(row)

    def list_analysis_batches(
        self,
        *,
        date_value: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            sql = "SELECT * FROM analysis_batches"
            params: list[Any] = []
            conditions = []
            if date_value:
                conditions.append("start_at LIKE ?")
                params.append(f"{date_value}%")
            if status:
                conditions.append("status = ?")
                params.append(status)
            if conditions:
                sql += " WHERE " + " AND ".join(conditions)
            sql += " ORDER BY start_at DESC, id DESC"
            rows = self._conn.execute(sql, params).fetchall()
            return [self._row_to_dict(row) or {} for row in rows]

    def get_pending_analysis_batch(self) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT * FROM analysis_batches
                WHERE status = 'pending'
                ORDER BY start_at ASC, id ASC
                LIMIT 1
                """
            ).fetchone()
            return self._row_to_dict(row)

    def mark_analysis_batch_processing(self, batch_id: int) -> None:
        with self._lock:
            now = utc_now()
            self._conn.execute(
                """
                UPDATE analysis_batches
                SET status = 'processing', observation_run_started_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (now, now, batch_id),
            )
            self._conn.commit()

    def mark_analysis_batch_completed(self, batch_id: int) -> dict[str, Any] | None:
        with self._lock:
            now = utc_now()
            self._conn.execute(
                """
                UPDATE analysis_batches
                SET status = 'completed', observation_run_finished_at = ?, updated_at = ?, error_message = NULL
                WHERE id = ?
                """,
                (now, now, batch_id),
            )
            self._conn.commit()
        return self.get_analysis_batch(batch_id)

    def mark_analysis_batch_failed(self, batch_id: int, error_message: str) -> dict[str, Any] | None:
        with self._lock:
            now = utc_now()
            self._conn.execute(
                """
                UPDATE analysis_batches
                SET status = 'failed', error_message = ?, observation_run_finished_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (error_message, now, now, batch_id),
            )
            self._conn.commit()
        return self.get_analysis_batch(batch_id)

    def reset_analysis_batch(self, batch_id: int) -> dict[str, Any] | None:
        with self._lock:
            now = utc_now()
            self._conn.execute("DELETE FROM observations WHERE batch_id = ?", (batch_id,))
            self._conn.execute(
                """
                UPDATE analysis_batches
                SET status = 'pending', skip_reason = NULL, error_message = NULL,
                    observation_run_started_at = NULL, observation_run_finished_at = NULL, updated_at = ?
                WHERE id = ?
                """,
                (now, batch_id),
            )
            self._conn.commit()
        return self.get_analysis_batch(batch_id)

    def get_batch_captures(self, batch_id: int) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT c.*
                FROM batch_captures bc
                JOIN timeline_captures c ON c.id = bc.capture_id
                WHERE bc.batch_id = ?
                ORDER BY bc.seq ASC
                """,
                (batch_id,),
            ).fetchall()
            return [self._timeline_capture_row(row) or {} for row in rows]

    def create_observations(self, batch_id: int, observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
        with self._lock:
            created_at = utc_now()
            for item in observations:
                self._conn.execute(
                    """
                    INSERT INTO observations (
                        batch_id, start_at, end_at, summary, detail, confidence, raw_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        batch_id,
                        item["start_at"],
                        item["end_at"],
                        item["summary"],
                        item["detail"],
                        item.get("confidence"),
                        json.dumps(item.get("raw_json") or item, ensure_ascii=False),
                        created_at,
                    ),
                )
            self._conn.commit()
        return self.list_observations(batch_id=batch_id)

    def list_observations(
        self,
        *,
        date_value: str | None = None,
        batch_id: int | None = None,
        start_at: str | None = None,
        end_at: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            sql = "SELECT * FROM observations"
            params: list[Any] = []
            conditions = []
            if date_value:
                conditions.append("start_at LIKE ?")
                params.append(f"{date_value}%")
            if batch_id is not None:
                conditions.append("batch_id = ?")
                params.append(batch_id)
            if start_at is not None:
                conditions.append("end_at >= ?")
                params.append(start_at)
            if end_at is not None:
                conditions.append("start_at <= ?")
                params.append(end_at)
            if conditions:
                sql += " WHERE " + " AND ".join(conditions)
            sql += " ORDER BY start_at ASC, id ASC"
            rows = self._conn.execute(sql, params).fetchall()
            return [self._observation_row(row) or {} for row in rows]

    def create_timeline_run(
        self,
        *,
        trigger_batch_id: int,
        window_start_at: str,
        window_end_at: str,
    ) -> dict[str, Any]:
        with self._lock:
            created_at = utc_now()
            cursor = self._conn.execute(
                """
                INSERT INTO timeline_runs (
                    trigger_batch_id, window_start_at, window_end_at, status, error_message, created_at, finished_at
                ) VALUES (?, ?, ?, 'processing', NULL, ?, NULL)
                """,
                (trigger_batch_id, window_start_at, window_end_at, created_at),
            )
            self._conn.commit()
            return self.get_timeline_run(int(cursor.lastrowid)) or {}

    def get_timeline_run(self, run_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM timeline_runs WHERE id = ?",
                (run_id,),
            ).fetchone()
            return self._row_to_dict(row)

    def mark_timeline_run_completed(self, run_id: int) -> dict[str, Any] | None:
        with self._lock:
            now = utc_now()
            self._conn.execute(
                """
                UPDATE timeline_runs
                SET status = 'completed', error_message = NULL, finished_at = ?
                WHERE id = ?
                """,
                (now, run_id),
            )
            self._conn.commit()
        return self.get_timeline_run(run_id)

    def mark_timeline_run_failed(self, run_id: int, error_message: str) -> dict[str, Any] | None:
        with self._lock:
            now = utc_now()
            self._conn.execute(
                """
                UPDATE timeline_runs
                SET status = 'failed', error_message = ?, finished_at = ?
                WHERE id = ?
                """,
                (error_message, now, run_id),
            )
            self._conn.commit()
        return self.get_timeline_run(run_id)

    def list_timeline_entries(
        self,
        *,
        date_value: str | None = None,
        start_at: str | None = None,
        end_at: str | None = None,
        include_deleted: bool = False,
    ) -> list[dict[str, Any]]:
        with self._lock:
            sql = "SELECT * FROM timeline_entries"
            params: list[Any] = []
            conditions = []
            if not include_deleted:
                conditions.append("is_deleted = 0")
            if date_value:
                conditions.append("start_at LIKE ?")
                params.append(f"{date_value}%")
            if start_at is not None:
                conditions.append("end_at >= ?")
                params.append(start_at)
            if end_at is not None:
                conditions.append("start_at <= ?")
                params.append(end_at)
            if conditions:
                sql += " WHERE " + " AND ".join(conditions)
            sql += " ORDER BY start_at ASC, id ASC"
            rows = self._conn.execute(sql, params).fetchall()
            return [self._row_to_dict(row) or {} for row in rows]

    def get_timeline_entry(self, entry_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM timeline_entries WHERE id = ?",
                (entry_id,),
            ).fetchone()
            return self._row_to_dict(row)

    def list_timeline_entries_for_observation_ids(self, observation_ids: list[int]) -> list[dict[str, Any]]:
        if not observation_ids:
            return []
        placeholders = ",".join("?" for _ in observation_ids)
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT DISTINCT te.*
                FROM timeline_entries te
                JOIN timeline_entry_observations teo ON teo.timeline_entry_id = te.id
                WHERE teo.observation_id IN ({placeholders})
                  AND te.is_deleted = 0
                ORDER BY te.start_at DESC, te.id DESC
                """,
                observation_ids,
            ).fetchall()
            return [self._row_to_dict(row) or {} for row in rows]

    def replace_timeline_entries_in_range(
        self,
        *,
        run_id: int,
        window_start_at: str,
        window_end_at: str,
        entries: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        with self._lock:
            created_at = utc_now()
            self._conn.execute(
                """
                UPDATE timeline_entries
                SET is_deleted = 1, superseded_by_run_id = ?
                WHERE is_deleted = 0 AND start_at <= ? AND end_at >= ?
                """,
                (run_id, window_end_at, window_start_at),
            )
            created_ids: list[int] = []
            for entry in entries:
                cursor = self._conn.execute(
                    """
                    INSERT INTO timeline_entries (
                        start_at, end_at, title, summary, category, confidence,
                        source_window_start_at, source_window_end_at, is_deleted,
                        superseded_by_run_id, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?)
                    """,
                    (
                        entry["start_at"],
                        entry["end_at"],
                        entry["title"],
                        entry["summary"],
                        entry.get("category", "unknown"),
                        entry.get("confidence"),
                        window_start_at,
                        window_end_at,
                        created_at,
                    ),
                )
                created_ids.append(int(cursor.lastrowid))
                for observation_id in entry.get("observation_ids", []):
                    self._conn.execute(
                        """
                        INSERT OR IGNORE INTO timeline_entry_observations (timeline_entry_id, observation_id)
                        VALUES (?, ?)
                        """,
                        (int(cursor.lastrowid), observation_id),
                    )
            self._conn.commit()
            if not created_ids:
                return []
            placeholders = ",".join("?" for _ in created_ids)
            rows = self._conn.execute(
                f"SELECT * FROM timeline_entries WHERE id IN ({placeholders}) ORDER BY start_at ASC, id ASC",
                created_ids,
            ).fetchall()
            return [self._row_to_dict(row) or {} for row in rows]

    def get_timeline_entry_observations(self, entry_id: int) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT o.*
                FROM timeline_entry_observations teo
                JOIN observations o ON o.id = teo.observation_id
                WHERE teo.timeline_entry_id = ?
                ORDER BY o.start_at ASC, o.id ASC
                """,
                (entry_id,),
            ).fetchall()
            return [self._observation_row(row) or {} for row in rows]

    def get_analysis_batch_detail(self, batch_id: int) -> dict[str, Any] | None:
        batch = self.get_analysis_batch(batch_id)
        if batch is None:
            return None
        return {
            "batch": batch,
            "captures": self.get_batch_captures(batch_id),
            "observations": self.list_observations(batch_id=batch_id),
        }

    def get_timeline_entries_for_date(self, date_value: str) -> dict[str, Any]:
        entries = self.list_timeline_entries(date_value=date_value)
        counts = {
            "entries": len(entries),
            "observations": len(self.list_observations(date_value=date_value)),
            "batches": len(self.list_analysis_batches(date_value=date_value)),
            "captures": len(self.list_timeline_captures(date_value=date_value)),
        }
        return {
            "date": date_value,
            "counts": counts,
            "entries": entries,
        }

    def get_latest_timeline_markers(self) -> dict[str, Any]:
        with self._lock:
            def scalar(query: str) -> Any:
                row = self._conn.execute(query).fetchone()
                return row[0] if row else None

            return {
                "last_capture_at": scalar("SELECT MAX(captured_at) FROM timeline_captures WHERE status = 'captured'"),
                "last_batch_at": scalar("SELECT MAX(end_at) FROM analysis_batches"),
                "last_analysis_at": scalar(
                    "SELECT MAX(observation_run_finished_at) FROM analysis_batches WHERE status = 'completed'"
                ),
                "last_recompute_at": scalar(
                    "SELECT MAX(finished_at) FROM timeline_runs WHERE status = 'completed'"
                ),
                "last_error": scalar(
                    """
                    SELECT error_message
                    FROM timeline_runs
                    WHERE status = 'failed' AND error_message IS NOT NULL
                    ORDER BY id DESC
                    LIMIT 1
                    """
                )
                or scalar(
                    """
                    SELECT error_message
                    FROM analysis_batches
                    WHERE status = 'failed' AND error_message IS NOT NULL
                    ORDER BY id DESC
                    LIMIT 1
                    """
                ),
                "counts": {
                    "captures": self.count_table("timeline_captures"),
                    "batches": self.count_table("analysis_batches"),
                    "observations": self.count_table("observations"),
                    "entries": int(
                        self._conn.execute(
                            "SELECT COUNT(*) FROM timeline_entries WHERE is_deleted = 0"
                        ).fetchone()[0]
                    ),
                },
            }

    def list_timeline_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM timeline_runs ORDER BY created_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [self._row_to_dict(row) or {} for row in rows]

    def count_table(self, table: str) -> int:
        with self._lock:
            return int(self._conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
