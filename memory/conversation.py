"""
memory/conversation.py — SQLite-backed episodic conversation memory.

Stores every exchange (user turn + assistant turn) with metadata.
Provides retrieval by recency and by session ID.

Schema (table: messages):
    id          INTEGER PRIMARY KEY
    session_id  TEXT    — groups messages into conversations
    role        TEXT    — 'user' or 'assistant'
    content     TEXT    — raw message text
    timestamp   TEXT    — ISO-8601 datetime
    intent      TEXT    — classified intent of the user's message (nullable)

Usage:
    from memory.conversation import ConversationMemory
    from core.config import load_config

    cfg = load_config()
    mem = ConversationMemory(cfg)
    mem.add("user", "What is the capital of France?")
    mem.add("assistant", "Paris.")
    history = mem.get_recent(n=20)
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from loguru import logger

from core.config import DayzeeConfig


class ConversationMemory:
    """SQLite-backed store for conversation history.

    Attributes:
        config:     Root DayzeeConfig.
        db_path:    Path to the SQLite database file.
        session_id: Active session identifier. A new UUID is generated
                    at startup unless explicitly provided.
    """

    def __init__(self, config: DayzeeConfig, session_id: Optional[str] = None) -> None:
        """Initialise the database connection and ensure the schema exists.

        Creates the SQLite file and 'messages' table if they do not exist.

        Args:
            config:     Loaded DayzeeConfig.
            session_id: Optional session ID to resume a previous conversation.
                        If not provided, a new UUID is generated.
        """
        import uuid
        self.config = config
        self.db_path: Path = config.paths.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.session_id: str = session_id or str(uuid.uuid4())
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._ensure_schema()
        logger.debug("ConversationMemory ready | db={} session={}", self.db_path, self.session_id[:8])

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def add(self, role: str, content: str, intent: Optional[str] = None) -> None:
        """Persist a single message to the database.

        Args:
            role:    'user' or 'assistant'.
            content: The raw message text.
            intent:  Optional classified intent string (e.g., 'file', 'code').
        """
        ts = datetime.now(timezone.utc).isoformat()
        self._conn.execute(
            "INSERT INTO messages (session_id, role, content, timestamp, intent) "
            "VALUES (?, ?, ?, ?, ?)",
            (self.session_id, role, content, ts, intent),
        )
        self._conn.commit()

    def get_recent(self, n: int = 20) -> list[dict]:
        """Return the most recent n messages for the current session.

        Args:
            n: Maximum number of messages to return (default: 20).

        Returns:
            List of message dicts in chronological order:
            [{"role": str, "content": str, "timestamp": str}, ...]
        """
        rows = self._conn.execute(
            "SELECT role, content, timestamp FROM messages "
            "WHERE session_id = ? ORDER BY id DESC LIMIT ?",
            (self.session_id, n),
        ).fetchall()
        return [{"role": r["role"], "content": r["content"], "timestamp": r["timestamp"]} for r in reversed(rows)]

    def get_session(self, session_id: str) -> list[dict]:
        """Return all messages for a specific session.

        Args:
            session_id: The session UUID to retrieve.

        Returns:
            List of message dicts in chronological order.
        """
        rows = self._conn.execute(
            "SELECT role, content, timestamp FROM messages "
            "WHERE session_id = ? ORDER BY id ASC",
            (session_id,),
        ).fetchall()
        return [{"role": r["role"], "content": r["content"], "timestamp": r["timestamp"]} for r in rows]

    def list_sessions(self, limit: int = 20) -> list[dict]:
        """Return metadata for recent sessions.

        Args:
            limit: Maximum number of sessions to return (default: 20).

        Returns:
            List of session summary dicts:
            [{"session_id": str, "start": str, "message_count": int}, ...]
        """
        rows = self._conn.execute(
            "SELECT session_id, MIN(timestamp) as start, COUNT(*) as cnt "
            "FROM messages GROUP BY session_id ORDER BY start DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [{"session_id": r["session_id"], "start": r["start"], "message_count": r["cnt"]} for r in rows]

    def clear_session(self) -> None:
        """Delete all messages for the current session.

        Used to start fresh without changing the session ID.
        """
        self._conn.execute("DELETE FROM messages WHERE session_id = ?", (self.session_id,))
        self._conn.commit()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _ensure_schema(self) -> None:
        """Create the 'messages' table if it does not exist."""
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT    NOT NULL,
                role       TEXT    NOT NULL,
                content    TEXT    NOT NULL,
                timestamp  TEXT    NOT NULL,
                intent     TEXT
            )
        """)
        self._conn.execute("CREATE INDEX IF NOT EXISTS idx_session ON messages (session_id)")
        self._conn.commit()
