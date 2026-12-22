import stat

from email_gateway.archive import Address
from email_gateway.pipeline import EmailText, apply_rules
from email_gateway.scope import Scope
from email_gateway.sync import archived_email, merge_changes, safe_addresses, triage
from email_gateway.syncstate import SyncState

SCOPE = Scope(frozenset({"trash", "junk"}), "2024-01-01T00:00:00Z")


def meta(id_, mailboxes=("inbox",), received="2025-01-01T00:00:00Z"):
    return {"id": id_, "mailboxIds": {m: True for m in mailboxes}, "receivedAt": received}


def test_triage():
    metadata = [
        meta("moved-to-trash", ["trash"]),
        meta("too-old", received="2023-12-31T00:00:00Z"),
        meta("known", ["inbox", "receipts"]),
        meta("new"),
    ]
    requested = ["gone", "moved-to-trash", "too-old", "known", "new"]
    plan = triage(metadata, requested, SCOPE, processed={"known", "moved-to-trash"})
    assert plan.remove == ["gone", "moved-to-trash", "too-old"]
    assert plan.update == {"known": ["inbox", "receipts"]}
    assert plan.fetch == ["new"]


def test_merge_changes_drops_destroyed_and_duplicates():
    pages = [
        {"created": ["a", "b"], "updated": ["c"], "destroyed": []},
        {"created": ["d"], "updated": ["a", "c"], "destroyed": ["b"]},
    ]
    assert merge_changes(pages) == (["a", "c", "d"], ["b"])


def jmap_email(**overrides):
    return {
        "id": "M1",
        "threadId": "T1",
        "receivedAt": "2025-03-01T09:00:00Z",
        "sentAt": "2025-03-01T08:59:00Z",
        "mailboxIds": {"receipts": True, "inbox": True},
        "from": [{"name": "Shop", "email": "orders@shop.example"}],
        "to": [{"name": None, "email": "me@example.org"}],
        "cc": [{"name": "Partner", "email": "p@example.org"}],
        "bcc": None,
        "subject": "Sign-in code",
        "textBody": [{"partId": "1", "type": "text/plain"}],
        "bodyValues": {"1": {"value": "Your code is 482913"}},
        "headers": [],
        **overrides,
    }


def test_archived_email_holds_only_the_sanitised_text():
    email = jmap_email()
    outcome = apply_rules(EmailText.from_jmap(email))
    archived = archived_email(email, outcome)
    assert archived.body == "Your code is [code removed]"
    assert archived.redacted
    assert archived.sender == [Address("Shop", "orders@shop.example")]
    assert archived.recipients == [Address(None, "me@example.org"), Address("Partner", "p@example.org")]
    assert archived.mailbox_ids == ["inbox", "receipts"]
    assert archived.sent_at == "2025-03-01T08:59:00Z"


def test_display_names_with_secrets_are_dropped():
    addresses = [
        {"name": "Code: 482913", "email": "a@x.com"},
        {"name": "Backup codes", "email": "b@x.com"},
        {"name": "Alice\u200b Martin", "email": "c@x.com"},
    ]
    assert safe_addresses(addresses) == [
        Address(None, "a@x.com"),
        Address(None, "b@x.com"),
        Address("Alice Martin", "c@x.com"),
    ]


def test_sync_state_records_decisions_privately(tmp_path):
    state = SyncState(tmp_path / "state.db")
    state.record("a", "QUARANTINE", ["recovery codes"])
    state.record("b", "SAFE", [])
    state.set("email_state", "s1")
    state.forget(["b"])
    assert state.processed_ids() == {"a"}
    assert state.counts() == {"QUARANTINE": 1}
    assert state.get("email_state") == "s1"
    assert stat.S_IMODE((tmp_path / "state.db").stat().st_mode) == 0o600
    state.close()
