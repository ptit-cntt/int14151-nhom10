"""Lưu feedback người dùng (SQLite) - dữ liệu cho vòng cải tiến prompt/testset."""

from __future__ import annotations

import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    rating TEXT NOT NULL CHECK (rating IN ('up', 'down')),
    comment TEXT,
    llm TEXT,
    prompt_version TEXT
)
"""


class FeedbackStore:
    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._connection = sqlite3.connect(db_path, check_same_thread=False)
        self._connection.execute(_SCHEMA)
        self._connection.commit()

    def add(
        self,
        question: str,
        answer: str,
        rating: str,
        comment: str | None,
        llm: str,
        prompt_version: str,
    ) -> int:
        with self._lock:
            cursor = self._connection.execute(
                "INSERT INTO feedback (created_at, question, answer, rating, comment,"
                " llm, prompt_version) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    datetime.now(UTC).isoformat(),
                    question,
                    answer,
                    rating,
                    comment,
                    llm,
                    prompt_version,
                ),
            )
            self._connection.commit()
            return int(cursor.lastrowid)

    def summary(self) -> dict[str, int]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT rating, COUNT(*) FROM feedback GROUP BY rating"
            ).fetchall()
        return {rating: count for rating, count in rows}
