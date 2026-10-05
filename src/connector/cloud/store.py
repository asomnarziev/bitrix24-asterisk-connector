"""SQLite storage. Fine for a single instance; swap for PostgreSQL before scaling out."""

import secrets
import sqlite3
import threading
from dataclasses import dataclass


@dataclass
class Portal:
    member_id: str
    domain: str
    client_endpoint: str
    access_token: str
    refresh_token: str
    expires_at: float
    agent_token: str


@dataclass
class CallRecord:
    member_id: str
    call_ref: str
    bitrix_call_id: str
    user_id: int


class Store:
    def __init__(self, path: str) -> None:
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock, self._db:
            self._db.executescript("""
            CREATE TABLE IF NOT EXISTS portals (
                member_id TEXT PRIMARY KEY, domain TEXT, client_endpoint TEXT,
                access_token TEXT, refresh_token TEXT, expires_at REAL, agent_token TEXT);
            CREATE TABLE IF NOT EXISTS extensions (
                member_id TEXT, extension TEXT, user_id INTEGER,
                PRIMARY KEY (member_id, extension));
            CREATE TABLE IF NOT EXISTS calls (
                member_id TEXT, call_ref TEXT, bitrix_call_id TEXT, user_id INTEGER,
                PRIMARY KEY (member_id, call_ref));
            """)

    def save_portal(self, p: Portal) -> Portal:
        """Insert or update tokens; an existing agent_token is kept."""
        with self._lock, self._db:
            row = self._db.execute(
                "SELECT agent_token FROM portals WHERE member_id=?", (p.member_id,)
            ).fetchone()
            p.agent_token = row["agent_token"] if row else secrets.token_urlsafe(32)
            self._db.execute(
                "INSERT OR REPLACE INTO portals VALUES (?,?,?,?,?,?,?)",
                (
                    p.member_id,
                    p.domain,
                    p.client_endpoint,
                    p.access_token,
                    p.refresh_token,
                    p.expires_at,
                    p.agent_token,
                ),
            )
        return p

    def get_portal(self, member_id: str) -> Portal | None:
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM portals WHERE member_id=?", (member_id,)
            ).fetchone()
        return Portal(**dict(row)) if row else None

    def set_extension(self, member_id: str, extension: str, user_id: int) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO extensions VALUES (?,?,?)",
                (member_id, extension, user_id),
            )

    def get_user_id(self, member_id: str, extension: str) -> int | None:
        with self._lock:
            row = self._db.execute(
                "SELECT user_id FROM extensions WHERE member_id=? AND extension=?",
                (member_id, extension),
            ).fetchone()
        return row["user_id"] if row else None

    def get_extension(self, member_id: str, user_id: int) -> str | None:
        with self._lock:
            row = self._db.execute(
                "SELECT extension FROM extensions WHERE member_id=? AND user_id=?",
                (member_id, user_id),
            ).fetchone()
        return row["extension"] if row else None

    def list_extensions(self, member_id: str) -> dict[str, int]:
        with self._lock:
            rows = self._db.execute(
                "SELECT extension, user_id FROM extensions WHERE member_id=?", (member_id,)
            ).fetchall()
        return {r["extension"]: r["user_id"] for r in rows}

    def save_call(self, c: CallRecord) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO calls VALUES (?,?,?,?)",
                (c.member_id, c.call_ref, c.bitrix_call_id, c.user_id),
            )

    def get_call(self, member_id: str, call_ref: str) -> CallRecord | None:
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM calls WHERE member_id=? AND call_ref=?", (member_id, call_ref)
            ).fetchone()
        return CallRecord(**dict(row)) if row else None
