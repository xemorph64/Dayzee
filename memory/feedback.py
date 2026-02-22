"""
memory/feedback.py — Explicit feedback collection and storage.

Stores user ratings (👍/👎/✏️) on assistant responses with timestamps,
the original exchange, and optional correction text. Data is persisted
to a SQLite table alongside conversation memory.

This data feeds the reflection cycle (Phase 4) and future fine-tuning
(Phase 6: DPO/RLHF on preference pairs).

Usage:
    from memory.feedback import FeedbackStore

    store = FeedbackStore(cfg)
    store.record(
        user_input="explain decorators",
        assistant_response="A decorator is...",
        rating="up",
    )
    stats = store.summary()  # {"up": 42, "down": 3, "edit": 1, "total": 46}
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from loguru import logger

from core.config import DayzeeConfig


# Valid rating values
RATINGS = {"up", "down", "edit"}


class FeedbackStore:
    """SQLite-backed store for user feedback on assistant responses.

    Attributes:
        config:  Root DayzeeConfig.
        db_path: Path to the SQLite database file.
    """

    def __init__(self, config: DayzeeConfig) -> None:
        """Initialise the feedback database.

        Creates the SQLite file and ``feedback`` table if they do not exist.
        Uses the same database file as ConversationMemory.

        Args:
            config: Loaded DayzeeConfig.
        """
        self.config = config
        self.db_path: Path = config.paths.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._ensure_schema()
        logger.debug("FeedbackStore ready | db={}", self.db_path)

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def record(
        self,
        user_input: str,
        assistant_response: str,
        rating: str,
        correction: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> int:
        """Record a feedback entry for a specific exchange.

        Args:
            user_input:          The user's original message.
            assistant_response:  The assistant's response being rated.
            rating:              One of ``'up'``, ``'down'``, ``'edit'``.
            correction:          Optional corrected response text (for ``'edit'``).
            session_id:          Optional session identifier for grouping.

        Returns:
            The row ID of the inserted feedback entry.

        Raises:
            ValueError: If the rating is not one of the valid values.
        """
        if rating not in RATINGS:
            raise ValueError(f"Invalid rating '{rating}'. Must be one of: {RATINGS}")

        ts = datetime.now(timezone.utc).isoformat()
        cursor = self._conn.execute(
            "INSERT INTO feedback "
            "(timestamp, session_id, user_input, assistant_response, rating, correction) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (ts, session_id, user_input, assistant_response, rating, correction),
        )
        self._conn.commit()
        row_id = cursor.lastrowid
        logger.info("Feedback recorded: {} (id={})", rating, row_id)
        return row_id

    def summary(self) -> dict[str, int]:
        """Get aggregate counts of each rating type.

        Returns:
            Dict with keys ``'up'``, ``'down'``, ``'edit'``, ``'total'``.
        """
        rows = self._conn.execute(
            "SELECT rating, COUNT(*) as cnt FROM feedback GROUP BY rating"
        ).fetchall()
        counts = {r["rating"]: r["cnt"] for r in rows}
        return {
            "up": counts.get("up", 0),
            "down": counts.get("down", 0),
            "edit": counts.get("edit", 0),
            "total": sum(counts.values()),
        }

    def get_recent(self, n: int = 20) -> list[dict]:
        """Return the most recent n feedback entries.

        Args:
            n: Maximum number of entries to return (default: 20).

        Returns:
            List of feedback dicts in reverse-chronological order.
        """
        rows = self._conn.execute(
            "SELECT * FROM feedback ORDER BY id DESC LIMIT ?", (n,)
        ).fetchall()
        return [dict(r) for r in rows]

    def get_negative(self, n: int = 50) -> list[dict]:
        """Return the most recent negative feedback (``'down'`` or ``'edit'``).

        These are the most useful entries for the reflection cycle —
        they indicate where Dayzee's responses need improvement.

        Args:
            n: Maximum number of entries to return (default: 50).

        Returns:
            List of feedback dicts in reverse-chronological order.
        """
        rows = self._conn.execute(
            "SELECT * FROM feedback WHERE rating IN ('down', 'edit') "
            "ORDER BY id DESC LIMIT ?",
            (n,),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_positive(self, n: int = 50) -> list[dict]:
        """Return the most recent positive feedback (``'up'``).

        Useful for curating fine-tuning datasets (Phase 6).

        Args:
            n: Maximum number of entries to return (default: 50).

        Returns:
            List of feedback dicts in reverse-chronological order.
        """
        rows = self._conn.execute(
            "SELECT * FROM feedback WHERE rating = 'up' "
            "ORDER BY id DESC LIMIT ?",
            (n,),
        ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _ensure_schema(self) -> None:
        """Create the ``feedback`` table if it does not exist."""
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS feedback (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp           TEXT    NOT NULL,
                session_id          TEXT,
                user_input          TEXT    NOT NULL,
                assistant_response  TEXT    NOT NULL,
                rating              TEXT    NOT NULL,
                correction          TEXT
            )
        """)
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_feedback_rating ON feedback (rating)"
        )
        self._conn.commit()
