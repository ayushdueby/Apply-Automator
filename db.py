import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional


@dataclass
class AppliedJob:
    title: str
    company: str
    url: str
    applied_at: str


class JobDatabase:
    """SQLite-backed store for applied job URLs."""

    def __init__(self, db_path: str = "applied_jobs.db") -> None:
        self.db_path = Path(db_path)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._create_tables()

    def _create_tables(self) -> None:
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS applied_jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    company TEXT NOT NULL,
                    url TEXT NOT NULL UNIQUE,
                    applied_at TEXT NOT NULL
                )
                """
            )
            self._conn.commit()

    def has_applied(self, url: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM applied_jobs WHERE url = ? LIMIT 1", (url,)
            ).fetchone()
        return row is not None

    def mark_applied(self, title: str, company: str, url: str) -> bool:
        """Insert a successful application. Returns True if inserted, False if duplicate."""
        timestamp = datetime.now().isoformat(timespec="seconds")
        with self._lock:
            try:
                self._conn.execute(
                    """
                    INSERT INTO applied_jobs (title, company, url, applied_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (title.strip(), company.strip(), url.strip(), timestamp),
                )
                self._conn.commit()
                return True
            except sqlite3.IntegrityError:
                return False

    def get_by_url(self, url: str) -> Optional[AppliedJob]:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT title, company, url, applied_at
                FROM applied_jobs
                WHERE url = ?
                LIMIT 1
                """,
                (url,),
            ).fetchone()
        if not row:
            return None
        return AppliedJob(title=row[0], company=row[1], url=row[2], applied_at=row[3])

    def close(self) -> None:
        with self._lock:
            self._conn.close()

