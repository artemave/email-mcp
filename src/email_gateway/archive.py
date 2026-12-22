import json
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS emails (
    rowid INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    thread_id TEXT NOT NULL,
    received_at TEXT NOT NULL,
    sent_at TEXT,
    sender TEXT NOT NULL,
    recipients TEXT NOT NULL,
    sender_text TEXT NOT NULL,
    recipient_text TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    mailbox_ids TEXT NOT NULL,
    redacted INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS emails_received ON emails (received_at);
CREATE INDEX IF NOT EXISTS emails_thread ON emails (thread_id, received_at);
CREATE TABLE IF NOT EXISTS mailboxes (id TEXT PRIMARY KEY, path TEXT NOT NULL);

CREATE VIRTUAL TABLE IF NOT EXISTS emails_fts USING fts5(
    subject, body, sender_text, recipient_text,
    content='emails', content_rowid='rowid', tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS emails_fts_insert AFTER INSERT ON emails BEGIN
    INSERT INTO emails_fts (rowid, subject, body, sender_text, recipient_text)
    VALUES (new.rowid, new.subject, new.body, new.sender_text, new.recipient_text);
END;
CREATE TRIGGER IF NOT EXISTS emails_fts_delete AFTER DELETE ON emails BEGIN
    INSERT INTO emails_fts (emails_fts, rowid, subject, body, sender_text, recipient_text)
    VALUES ('delete', old.rowid, old.subject, old.body, old.sender_text, old.recipient_text);
END;
"""
FILE_MODE = 0o640
SNIPPET_TOKENS = 24


@dataclass(frozen=True)
class Address:
    name: str | None
    email: str


@dataclass(frozen=True)
class ArchivedEmail:
    """A sanitised email: the only form in which mail enters the archive."""

    id: str
    thread_id: str
    received_at: str
    sent_at: str | None
    sender: list[Address]
    recipients: list[Address]
    subject: str
    body: str
    mailbox_ids: list[str]
    redacted: bool


class Archive:
    """The published, searchable database. Written only by sync."""

    def __init__(self, path: Path):
        os.close(os.open(path, os.O_CREAT | os.O_WRONLY, FILE_MODE))
        self._db = sqlite3.connect(path, autocommit=True)
        self._db.execute("PRAGMA journal_mode = DELETE")
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        self._db.close()

    def publish(self, email: ArchivedEmail) -> None:
        with self._transaction():
            self._db.execute("DELETE FROM emails WHERE id = ?", (email.id,))
            self._db.execute(
                "INSERT INTO emails (id, thread_id, received_at, sent_at, sender, recipients, "
                "sender_text, recipient_text, subject, body, mailbox_ids, redacted) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    email.id,
                    email.thread_id,
                    email.received_at,
                    email.sent_at,
                    _addresses_json(email.sender),
                    _addresses_json(email.recipients),
                    _addresses_text(email.sender),
                    _addresses_text(email.recipients),
                    email.subject,
                    email.body,
                    json.dumps(email.mailbox_ids),
                    email.redacted,
                ),
            )

    def remove(self, ids: list[str]) -> None:
        with self._transaction():
            self._db.executemany("DELETE FROM emails WHERE id = ?", ((i,) for i in ids))

    def set_mailbox_ids(self, email_id: str, mailbox_ids: list[str]) -> None:
        self._db.execute(
            "UPDATE emails SET mailbox_ids = ? WHERE id = ?", (json.dumps(mailbox_ids), email_id)
        )

    def set_mailboxes(self, paths: dict[str, str]) -> None:
        with self._transaction():
            self._db.execute("DELETE FROM mailboxes")
            self._db.executemany("INSERT INTO mailboxes (id, path) VALUES (?, ?)", paths.items())

    def ids(self) -> set[str]:
        return {r[0] for r in self._db.execute("SELECT id FROM emails")}

    def _transaction(self):
        return _Transaction(self._db)


class _Transaction:
    def __init__(self, db: sqlite3.Connection):
        self._db = db

    def __enter__(self) -> None:
        self._db.execute("BEGIN IMMEDIATE")

    def __exit__(self, kind, _value, _traceback) -> None:
        self._db.execute("ROLLBACK" if kind else "COMMIT")


class ArchiveReader:
    """Read-only access to the archive, for the MCP server."""

    def __init__(self, path: Path):
        self._db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        self._db.row_factory = sqlite3.Row

    def close(self) -> None:
        self._db.close()

    def search(
        self,
        query: str | None = None,
        sender: str | None = None,
        recipient: str | None = None,
        after: str | None = None,
        before: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[dict]:
        """Matches every word of the query (most relevant first), or lists newest first."""
        conditions, params = [], []
        if sender:
            conditions.append("e.sender_text LIKE ? ESCAPE '\\'")
            params.append(f"%{_escape_like(sender.lower())}%")
        if recipient:
            conditions.append("e.recipient_text LIKE ? ESCAPE '\\'")
            params.append(f"%{_escape_like(recipient.lower())}%")
        if after:
            conditions.append("e.received_at >= ?")
            params.append(after)
        if before:
            conditions.append("e.received_at < ?")
            params.append(before)

        match = _match_expression(query) if query else None
        if match:
            sql = (
                "SELECT e.*, snippet(emails_fts, 1, '', '', '…', ?) AS snippet "
                "FROM emails_fts JOIN emails e ON e.rowid = emails_fts.rowid "
                "WHERE emails_fts MATCH ?"
            )
            params = [SNIPPET_TOKENS, match, *params]
            order = "ORDER BY bm25(emails_fts, 4.0, 1.0, 2.0, 1.0), e.received_at DESC"
        else:
            sql = "SELECT e.*, substr(e.body, 1, 200) AS snippet FROM emails e WHERE 1"
            order = "ORDER BY e.received_at DESC"
        sql += "".join(f" AND {c}" for c in conditions) + f" {order} LIMIT ? OFFSET ?"
        rows = self._db.execute(sql, (*params, limit, offset))
        return [self._summary(r) for r in rows]

    def get(self, email_id: str) -> dict | None:
        row = self._db.execute("SELECT * FROM emails WHERE id = ?", (email_id,)).fetchone()
        return row and self._full(row)

    def thread(self, thread_id: str, limit: int = 20, offset: int = 0) -> list[dict]:
        rows = self._db.execute(
            "SELECT * FROM emails WHERE thread_id = ? ORDER BY received_at LIMIT ? OFFSET ?",
            (thread_id, limit, offset),
        )
        return [self._full(r) for r in rows]

    def recent(self, since: str, limit: int = 20, offset: int = 0) -> list[dict]:
        rows = self._db.execute(
            "SELECT *, substr(body, 1, 200) AS snippet FROM emails WHERE received_at >= ? "
            "ORDER BY received_at DESC LIMIT ? OFFSET ?",
            (since, limit, offset),
        )
        return [self._summary(r) for r in rows]

    def _summary(self, row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "thread_id": row["thread_id"],
            "received_at": row["received_at"],
            "from": json.loads(row["sender"]),
            "to": json.loads(row["recipients"]),
            "subject": row["subject"],
            "snippet": row["snippet"],
            "mailboxes": self._mailbox_paths(row["mailbox_ids"]),
            "redacted": bool(row["redacted"]),
        }

    def _full(self, row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "thread_id": row["thread_id"],
            "received_at": row["received_at"],
            "sent_at": row["sent_at"],
            "from": json.loads(row["sender"]),
            "to": json.loads(row["recipients"]),
            "subject": row["subject"],
            "body": row["body"],
            "mailboxes": self._mailbox_paths(row["mailbox_ids"]),
            "redacted": bool(row["redacted"]),
        }

    def _mailbox_paths(self, mailbox_ids: str) -> list[str]:
        ids = json.loads(mailbox_ids)
        rows = self._db.execute(
            f"SELECT path FROM mailboxes WHERE id IN ({','.join('?' * len(ids))}) ORDER BY path",
            ids,
        )
        return [r[0] for r in rows]


def _addresses_json(addresses: list[Address]) -> str:
    return json.dumps([{"name": a.name, "email": a.email} for a in addresses], ensure_ascii=False)


def _addresses_text(addresses: list[Address]) -> str:
    return " ".join(f"{a.name or ''} {a.email}".strip() for a in addresses).lower()


def _match_expression(query: str) -> str | None:
    """Each word becomes a quoted FTS term, so no query can use (or break on) FTS syntax."""
    words = query.split()
    return " ".join('"' + w.replace('"', '""') + '"' for w in words) or None


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
