"""
SQLite database: subjects and measurement sessions (Phase 10).

File: data\\rehabsense.db  (Python's built-in sqlite3, no server needed)

Tables
    subjects   id, code (pseudonymous, unique), display_name, notes, created_at
    sessions   id, subject_id, exercise, notes, status, timestamps, source info,
               recording_id, summary_json (key metrics), metrics_json (full analysis)

Privacy: use a pseudonymous subject code (e.g. "S001"). The display name is
optional and stays on this PC; it is printed on reports only if entered.

Every function opens its own short-lived connection, so the database can be
used safely from FastAPI's worker threads and from asyncio.to_thread().
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

SCHEMA_VERSION = 1
SUBJECT_CODE_RE = re.compile(r"^[A-Za-z0-9_\-]{1,20}$")
SESSION_STATUSES = ("recording", "analysing", "completed", "failed")

SCHEMA = """
CREATE TABLE IF NOT EXISTS subjects (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    code          TEXT NOT NULL UNIQUE,
    display_name  TEXT NOT NULL DEFAULT '',
    notes         TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id    INTEGER REFERENCES subjects(id) ON DELETE SET NULL,
    exercise      TEXT NOT NULL DEFAULT '',
    notes         TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL,
    started_at    TEXT NOT NULL,
    ended_at      TEXT,
    duration_s    REAL,
    source        TEXT,
    is_simulated  INTEGER NOT NULL DEFAULT 0,
    scenario      TEXT,
    recording_id  TEXT,
    error         TEXT,
    summary_json  TEXT,
    metrics_json  TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_subject ON sessions(subject_id, started_at);
"""

SESSION_COLUMNS = ("id", "subject_id", "exercise", "notes", "status", "started_at", "ended_at",
                   "duration_s", "source", "is_simulated", "scenario", "recording_id", "error")


class DatabaseError(ValueError):
    """Invalid input or missing record (mapped to HTTP 400/404)."""


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript(SCHEMA)
            db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ------------------------------------------------------------ subjects
    @staticmethod
    def validate_code(code: str) -> str:
        code = (code or "").strip()
        if not SUBJECT_CODE_RE.match(code):
            raise DatabaseError("subject code: 1-20 characters, letters, digits, '_' or '-' (e.g. S001)")
        return code

    def create_subject(self, code: str, display_name: str = "", notes: str = "") -> dict:
        code = self.validate_code(code)
        try:
            with self.connect() as db:
                cur = db.execute("INSERT INTO subjects (code, display_name, notes, created_at) VALUES (?, ?, ?, ?)",
                                 (code, display_name.strip()[:80], notes.strip()[:500], now_iso()))
                subject_id = cur.lastrowid
        except sqlite3.IntegrityError:
            raise DatabaseError(f"subject code '{code}' already exists") from None
        return self.get_subject(subject_id)

    def get_subject(self, subject_id: int) -> dict:
        with self.connect() as db:
            row = db.execute(
                "SELECT s.*, (SELECT COUNT(*) FROM sessions x WHERE x.subject_id = s.id) AS session_count, "
                "(SELECT MAX(started_at) FROM sessions x WHERE x.subject_id = s.id) AS last_session "
                "FROM subjects s WHERE s.id = ?", (subject_id,)).fetchone()
        if row is None:
            raise DatabaseError(f"subject {subject_id} not found")
        return dict(row)

    def find_subject(self, code: str) -> dict | None:
        with self.connect() as db:
            row = db.execute("SELECT id FROM subjects WHERE code = ?", (code.strip(),)).fetchone()
        return self.get_subject(row["id"]) if row else None

    def get_or_create_subject(self, code: str) -> dict:
        return self.find_subject(code) or self.create_subject(code)

    def list_subjects(self) -> list[dict]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT s.*, COUNT(x.id) AS session_count, MAX(x.started_at) AS last_session "
                "FROM subjects s LEFT JOIN sessions x ON x.subject_id = s.id "
                "GROUP BY s.id ORDER BY s.code").fetchall()
        return [dict(r) for r in rows]

    def update_subject(self, subject_id: int, display_name: str | None = None,
                       notes: str | None = None) -> dict:
        self.get_subject(subject_id)
        with self.connect() as db:
            if display_name is not None:
                db.execute("UPDATE subjects SET display_name = ? WHERE id = ?", (display_name.strip()[:80], subject_id))
            if notes is not None:
                db.execute("UPDATE subjects SET notes = ? WHERE id = ?", (notes.strip()[:500], subject_id))
        return self.get_subject(subject_id)

    def delete_subject(self, subject_id: int) -> None:
        self.get_subject(subject_id)
        with self.connect() as db:
            db.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))

    # ------------------------------------------------------------ sessions
    def create_session(self, *, subject_id: int | None, exercise: str, notes: str, status: str,
                       source: str | None, is_simulated: bool, scenario: str | None,
                       recording_id: str | None = None, started_at: str | None = None) -> dict:
        if status not in SESSION_STATUSES:
            raise DatabaseError(f"invalid status '{status}'")
        with self.connect() as db:
            cur = db.execute(
                "INSERT INTO sessions (subject_id, exercise, notes, status, started_at, source, is_simulated, "
                "scenario, recording_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (subject_id, exercise.strip()[:60], notes.strip()[:1000], status, started_at or now_iso(),
                 source, int(bool(is_simulated)), scenario, recording_id))
            session_id = cur.lastrowid
        return self.get_session(session_id)

    def update_session(self, session_id: int, **fields: Any) -> dict:
        allowed = {"status", "ended_at", "duration_s", "recording_id", "error", "notes", "exercise",
                   "summary", "metrics", "subject_id"}
        unknown = set(fields) - allowed
        if unknown:
            raise DatabaseError(f"cannot update {sorted(unknown)}")
        if "status" in fields and fields["status"] not in SESSION_STATUSES:
            raise DatabaseError(f"invalid status '{fields['status']}'")
        columns, values = [], []
        for key, value in fields.items():
            if key in ("summary", "metrics"):
                key, value = f"{key}_json", json.dumps(value) if value is not None else None
            columns.append(f"{key} = ?")
            values.append(value)
        if columns:
            with self.connect() as db:
                db.execute(f"UPDATE sessions SET {', '.join(columns)} WHERE id = ?", (*values, session_id))
        return self.get_session(session_id)

    def _row_to_session(self, row: sqlite3.Row, include_metrics: bool) -> dict:
        data = {k: row[k] for k in SESSION_COLUMNS}
        data["is_simulated"] = bool(data["is_simulated"])
        data["subject_code"] = row["subject_code"]
        data["subject_name"] = row["subject_name"]
        data["summary"] = json.loads(row["summary_json"]) if row["summary_json"] else None
        if include_metrics:
            data["metrics"] = json.loads(row["metrics_json"]) if row["metrics_json"] else None
        return data

    _SELECT = ("SELECT x.*, s.code AS subject_code, s.display_name AS subject_name "
               "FROM sessions x LEFT JOIN subjects s ON s.id = x.subject_id")

    def get_session(self, session_id: int, include_metrics: bool = False) -> dict:
        with self.connect() as db:
            row = db.execute(f"{self._SELECT} WHERE x.id = ?", (session_id,)).fetchone()
        if row is None:
            raise DatabaseError(f"session {session_id} not found")
        return self._row_to_session(row, include_metrics)

    def list_sessions(self, subject_id: int | None = None, limit: int = 200) -> list[dict]:
        query, args = self._SELECT, []
        if subject_id is not None:
            query += " WHERE x.subject_id = ?"
            args.append(subject_id)
        query += " ORDER BY x.started_at DESC, x.id DESC LIMIT ?"
        args.append(int(limit))
        with self.connect() as db:
            rows = db.execute(query, args).fetchall()
        return [self._row_to_session(r, False) for r in rows]

    def delete_session(self, session_id: int) -> None:
        self.get_session(session_id)
        with self.connect() as db:
            db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))

    def subject_trend(self, subject_id: int) -> list[dict]:
        """Completed sessions of one subject, oldest first, with their summaries."""
        sessions = [s for s in self.list_sessions(subject_id, limit=1000)
                    if s["status"] == "completed" and s["summary"]]
        sessions.reverse()
        return [{"id": s["id"], "started_at": s["started_at"], "exercise": s["exercise"],
                 "is_simulated": s["is_simulated"], **s["summary"]} for s in sessions]

    def mark_interrupted(self) -> int:
        """Sessions left in 'recording'/'analysing' by a crash or server stop -> failed."""
        with self.connect() as db:
            cur = db.execute("UPDATE sessions SET status = 'failed', error = 'server stopped during the session' "
                             "WHERE status IN ('recording', 'analysing')")
            return cur.rowcount
