import json
import os
import sqlite3
from collections.abc import Iterator
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pending (id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS emails (
    id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL,
    received_at TEXT NOT NULL,
    data TEXT NOT NULL
);
"""


class RawStore:
    """Private, unfiltered copy of fetched emails. Never exposed to the MCP server."""

    def __init__(self, path: Path):
        os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
        self._db = sqlite3.connect(path, autocommit=False)
        self._db.executescript(SCHEMA)
        self._db.commit()

    def close(self) -> None:
        self._db.close()

    def get_state(self, key: str) -> str | None:
        row = self._db.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
        return row and row[0]

    def start_import(self, state: dict[str, str], ids: list[str]) -> None:
        with self._db:
            self._db.executemany(
                "INSERT OR IGNORE INTO pending (id) SELECT ? WHERE NOT EXISTS "
                "(SELECT 1 FROM emails WHERE id = ?)",
                ((i, i) for i in ids),
            )
            self._db.executemany("INSERT INTO state (key, value) VALUES (?, ?)", state.items())

    def pending_ids(self, limit: int) -> list[str]:
        rows = self._db.execute("SELECT id FROM pending ORDER BY rowid LIMIT ?", (limit,))
        return [r[0] for r in rows]

    def save(self, emails: list[dict], processed_ids: list[str]) -> None:
        with self._db:
            self._db.executemany(
                "INSERT OR REPLACE INTO emails (id, thread_id, received_at, data) "
                "VALUES (?, ?, ?, ?)",
                ((e["id"], e["threadId"], e["receivedAt"], json.dumps(e)) for e in emails),
            )
            self._db.executemany("DELETE FROM pending WHERE id = ?", ((i,) for i in processed_ids))

    def emails_received_until(self, moment: str) -> Iterator[dict]:
        rows = self._db.execute("SELECT data FROM emails WHERE received_at <= ?", (moment,))
        return (json.loads(r[0]) for r in rows)

    def count_emails(self) -> int:
        return self._db.execute("SELECT count(*) FROM emails").fetchone()[0]

    def count_pending(self) -> int:
        return self._db.execute("SELECT count(*) FROM pending").fetchone()[0]
