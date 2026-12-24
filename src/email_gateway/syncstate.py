import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS processed (
    id TEXT PRIMARY KEY,
    decision TEXT NOT NULL,
    reasons TEXT NOT NULL,
    processed_at TEXT NOT NULL
);
"""


class SyncState:
    """Private sync position and per-email decisions, including why emails were withheld.

    Never exposed to the MCP server.
    """

    def __init__(self, path: Path):
        os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
        self._db = sqlite3.connect(path, autocommit=True)
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        self._db.close()

    def get(self, key: str) -> str | None:
        row = self._db.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
        return row and row[0]

    def set(self, key: str, value: str) -> None:
        self._db.execute("INSERT OR REPLACE INTO state (key, value) VALUES (?, ?)", (key, value))

    def delete(self, key: str) -> None:
        self._db.execute("DELETE FROM state WHERE key = ?", (key,))

    def processed_ids(self) -> set[str]:
        return {r[0] for r in self._db.execute("SELECT id FROM processed")}

    def record(self, email_id: str, decision: str, reasons: list[str]) -> None:
        self._db.execute(
            "INSERT OR REPLACE INTO processed (id, decision, reasons, processed_at) "
            "VALUES (?, ?, ?, ?)",
            (email_id, decision, json.dumps(reasons), datetime.now(UTC).isoformat()),
        )

    def forget(self, ids: list[str]) -> None:
        self._db.executemany("DELETE FROM processed WHERE id = ?", ((i,) for i in ids))

    def counts(self) -> dict[str, int]:
        rows = self._db.execute("SELECT decision, count(*) FROM processed GROUP BY decision")
        return dict(rows.fetchall())
