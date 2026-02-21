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
        raise NotImplementedError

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
        raise NotImplementedError

    def get_recent(self, n: int = 20) -> list[dict]:
        """Return the most recent n messages for the current session.

        Args:
            n: Maximum number of messages to return (default: 20).

        Returns:
            List of message dicts in chronological order:
            [{"role": str, "content": str, "timestamp": str}, ...]
        """
        raise NotImplementedError

    def get_session(self, session_id: str) -> list[dict]:
        """Return all messages for a specific session.

        Args:
            session_id: The session UUID to retrieve.

        Returns:
            List of message dicts in chronological order.
        """
        raise NotImplementedError

    def list_sessions(self, limit: int = 20) -> list[dict]:
        """Return metadata for recent sessions.

        Args:
            limit: Maximum number of sessions to return (default: 20).

        Returns:
            List of session summary dicts:
            [{"session_id": str, "start": str, "message_count": int}, ...]
        """
        raise NotImplementedError

    def clear_session(self) -> None:
        """Delete all messages for the current session.

        Used to start fresh without changing the session ID.
        """
        raise NotImplementedError

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _ensure_schema(self) -> None:
        """Create the 'messages' table if it does not exist."""
        raise NotImplementedError
