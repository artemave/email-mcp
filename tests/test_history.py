import pytest

from email_gateway.archive import Archive, ArchiveReader
from email_gateway.history import NoHistoryError, import_history
from email_gateway.rawstore import RawStore
from email_gateway.syncstate import SyncState

CUTOFF = "2024-06-01T00:00:00Z"


def raw_email(id_, received, body):
    return {
        "id": id_,
        "threadId": f"t-{id_}",
        "receivedAt": received,
        "sentAt": received,
        "mailboxIds": {"inbox": True},
        "from": [{"name": "Sender", "email": "sender@example.org"}],
        "to": [{"name": None, "email": "me@example.org"}],
        "subject": f"Email {id_}",
        "textBody": [{"partId": "1", "type": "text/plain"}],
        "bodyValues": {"1": {"value": body}},
        "headers": [],
    }


@pytest.fixture
def stores(tmp_path):
    raw = RawStore(tmp_path / "raw.db")
    raw.save(
        [
            raw_email("old", "2015-03-01T09:00:00Z", "Dinner at ours on Saturday?"),
            raw_email("old-code", "2019-03-01T09:00:00Z", "Your verification code is 482913"),
            raw_email("old-recovery", "2018-03-01T09:00:00Z",
                      "Your recovery codes:\n7KQ2-9XHD\nM4TP-2WZL\nR8BN-5CJF\nH3VY-6QSE"),
            raw_email("at-cutoff", CUTOFF, "Exactly at the cutoff"),
            raw_email("synced", "2024-07-01T09:00:00Z", "Raw text of a synced email"),
        ],
        [],
    )
    state = SyncState(tmp_path / "state.db")
    state.set("received_after", CUTOFF)
    state.set("email_state", "s1")
    archive = Archive(tmp_path / "archive.db")
    yield raw, state, archive, tmp_path / "archive.db"
    raw.close()
    state.close()
    archive.close()


def test_history_before_the_cutoff_is_published_through_the_rules(stores):
    raw, state, archive, path = stores
    import_history(raw, archive, state)

    reader = ArchiveReader(path)
    assert reader.get("old")["body"] == "Dinner at ours on Saturday?"
    assert reader.get("old-code")["body"] == "Your verification code is [code removed]"
    assert reader.get("old-recovery") is None
    assert reader.get("at-cutoff") is not None
    assert reader.get("synced") is None
    assert state.counts() == {"SAFE": 2, "REDACT": 1, "QUARANTINE": 1}
    reader.close()


def test_emails_the_sync_already_decided_are_left_alone(stores):
    raw, state, archive, path = stores
    state.record("old-code", "QUARANTINE", ["withheld by the model"])
    import_history(raw, archive, state)

    reader = ArchiveReader(path)
    assert reader.get("old-code") is None
    reader.close()


def test_afterwards_the_sync_covers_all_mail_and_re_lists_it(stores):
    raw, state, archive, _ = stores
    import_history(raw, archive, state)
    assert state.get("received_after") == ""
    assert state.get("email_state") is None

    with pytest.raises(NoHistoryError):
        import_history(raw, archive, state)


def test_a_sync_without_a_cutoff_has_no_history_to_import(stores):
    raw, state, archive, _ = stores
    state.set("received_after", "")
    with pytest.raises(NoHistoryError):
        import_history(raw, archive, state)
