import sqlite3
import stat

import pytest

from email_gateway.archive import Address, Archive, ArchivedEmail, ArchiveReader


def email(id_, subject="Hello", body="Body text", received="2025-01-01T10:00:00Z", **overrides):
    fields = dict(
        id=id_,
        thread_id=f"T{id_}",
        received_at=received,
        sent_at=received,
        sender=[Address("Alice Martin", "alice@example.com")],
        recipients=[Address(None, "me@example.org")],
        subject=subject,
        body=body,
        mailbox_ids=["inbox"],
        redacted=False,
    )
    return ArchivedEmail(**{**fields, **overrides})


@pytest.fixture
def archive(tmp_path):
    archive = Archive(tmp_path / "archive.db")
    archive.set_mailboxes({"inbox": "Inbox", "receipts": "Archive/Receipts"})
    yield archive
    archive.close()


@pytest.fixture
def reader(archive, tmp_path):
    reader = ArchiveReader(tmp_path / "archive.db")
    yield reader
    reader.close()


def ids(results):
    return [r["id"] for r in results]


def test_search_matches_every_word_and_ranks_subject_matches_first(archive, reader):
    archive.publish(email("a", subject="Invoice", body="your invoice for March is attached"))
    archive.publish(email("b", subject="Hello", body="March invoice reminder"))
    archive.publish(email("c", subject="Hello", body="nothing about it"))
    assert ids(reader.search("invoice march")) == ["a", "b"]


def test_search_ignores_accents_and_handles_cyrillic(archive, reader):
    archive.publish(email("a", body="Réunion à l'école demain"))
    archive.publish(email("b", body="Встреча в школе завтра"))
    assert ids(reader.search("ecole")) == ["a"]
    assert ids(reader.search("школе")) == ["b"]


@pytest.mark.parametrize("query", ['"', "AND OR", "NEAR(x", "a*", "col:value", "'; DROP TABLE emails"])
def test_search_syntax_in_queries_is_treated_as_words(archive, reader, query):
    archive.publish(email("a"))
    assert reader.search(query) == []


def test_search_filters_by_sender_recipient_and_dates(archive, reader):
    archive.publish(email("a", received="2024-06-01T00:00:00Z"))
    archive.publish(email("b", received="2025-06-01T00:00:00Z", sender=[Address("Bob", "bob@x.com")]))
    archive.publish(email("c", received="2025-07-01T00:00:00Z", recipients=[Address("Eve", "eve@y.com")]))
    assert ids(reader.search(sender="ALICE")) == ["c", "a"]
    assert ids(reader.search(sender="bob@x")) == ["b"]
    assert ids(reader.search(recipient="eve")) == ["c"]
    assert ids(reader.search(after="2025-01-01", before="2025-06-30")) == ["b"]


def test_like_wildcards_in_filters_are_literal(archive, reader):
    archive.publish(email("a"))
    assert reader.search(sender="%") == []
    assert reader.search(sender="_lice") == []


def test_search_pages(archive, reader):
    for n in range(5):
        archive.publish(email(f"e{n}", received=f"2025-01-0{n + 1}T00:00:00Z"))
    assert ids(reader.search(limit=2)) == ["e4", "e3"]
    assert ids(reader.search(limit=2, offset=2)) == ["e2", "e1"]


def test_get_returns_the_full_email_with_mailbox_paths(archive, reader):
    archive.publish(email("a", mailbox_ids=["receipts", "inbox"], redacted=True))
    result = reader.get("a")
    assert result["body"] == "Body text"
    assert result["from"] == [{"name": "Alice Martin", "email": "alice@example.com"}]
    assert result["mailboxes"] == ["Archive/Receipts", "Inbox"]
    assert result["redacted"] is True
    assert reader.get("missing") is None


def test_thread_is_in_date_order(archive, reader):
    archive.publish(email("b", thread_id="T", received="2025-01-02T00:00:00Z"))
    archive.publish(email("a", thread_id="T", received="2025-01-01T00:00:00Z"))
    archive.publish(email("c"))
    assert ids(reader.thread("T")) == ["a", "b"]


def test_recent_lists_newest_first_since_a_date(archive, reader):
    archive.publish(email("a", received="2025-01-01T00:00:00Z"))
    archive.publish(email("b", received="2025-02-01T00:00:00Z"))
    assert ids(reader.recent("2025-01-15")) == ["b"]


def test_removed_and_republished_emails_leave_no_trace_in_search(archive, reader):
    archive.publish(email("a", body="first version"))
    archive.publish(email("a", body="second version"))
    archive.publish(email("b", body="first draft"))
    assert ids(reader.search("version")) == ["a"]
    assert reader.search("first version") == []
    archive.remove(["a", "b"])
    assert reader.search("version") == [] and reader.search("draft") == []


def test_mailbox_changes_are_reflected(archive, reader):
    archive.publish(email("a"))
    archive.set_mailbox_ids("a", ["receipts"])
    assert reader.get("a")["mailboxes"] == ["Archive/Receipts"]


def test_reader_cannot_write(archive, reader):
    archive.publish(email("a"))
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        reader._db.execute("DELETE FROM emails")


def test_reader_keeps_reading_while_the_writer_is_mid_transaction(archive, reader, tmp_path):
    archive.publish(email("a"))
    writer = sqlite3.connect(tmp_path / "archive.db", autocommit=True)
    writer.execute("BEGIN IMMEDIATE")
    writer.execute("DELETE FROM emails")
    assert ids(reader.search()) == ["a"]
    writer.execute("COMMIT")
    assert reader.search() == []
    writer.close()


def test_archive_file_is_not_world_readable(archive, tmp_path):
    mode = stat.S_IMODE((tmp_path / "archive.db").stat().st_mode)
    assert mode & stat.S_IRWXO == 0


def test_reader_needs_no_write_access_to_the_archive_or_its_directory(tmp_path):
    archive = Archive(tmp_path / "archive.db")
    archive.publish(email("a"))
    archive.close()
    (tmp_path / "archive.db").chmod(0o440)
    tmp_path.chmod(0o550)
    try:
        reader = ArchiveReader(tmp_path / "archive.db")
        assert ids(reader.search()) == ["a"]
        reader.close()
    finally:
        tmp_path.chmod(0o750)


def test_an_archive_left_in_wal_mode_is_switched_to_a_rollback_journal(tmp_path):
    sqlite3.connect(tmp_path / "archive.db").execute("PRAGMA journal_mode = WAL").close()
    Archive(tmp_path / "archive.db").close()
    mode = sqlite3.connect(tmp_path / "archive.db").execute("PRAGMA journal_mode").fetchone()[0]
    assert mode == "delete"
