import json
import stat

from email_gateway.rawstore import RawStore


def email(id):
    return {"id": id, "threadId": f"t-{id}", "receivedAt": "2024-01-01T00:00:00Z", "subject": id}


def test_store_file_is_private(tmp_path):
    path = tmp_path / "raw.db"
    RawStore(path).close()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_import_resumes_from_pending_ids(tmp_path):
    path = tmp_path / "raw.db"
    store = RawStore(path)
    store.start_import({"email_state": "state-1"}, ["a", "b", "c"])
    store.save([email("a")], ["a", "b"])
    store.close()

    reopened = RawStore(path)
    assert reopened.get_state("email_state") == "state-1"
    assert reopened.pending_ids(10) == ["c"]
    assert reopened.count_emails() == 1


def test_already_fetched_ids_are_not_queued_again(tmp_path):
    store = RawStore(tmp_path / "raw.db")
    store.save([email("a")], [])
    store.start_import({"email_state": "state-1"}, ["a", "b"])
    assert store.pending_ids(10) == ["b"]


def test_saving_the_same_email_twice_keeps_one_copy(tmp_path):
    store = RawStore(tmp_path / "raw.db")
    store.save([email("a")], [])
    store.save([{**email("a"), "subject": "updated"}], [])
    assert store.count_emails() == 1
    [data] = store._db.execute("SELECT data FROM emails").fetchone()
    assert json.loads(data)["subject"] == "updated"
