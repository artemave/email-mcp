import pytest

from email_gateway.mailboxes import (
    Mailbox,
    MissingMailboxRoleError,
    excluded_mailbox_ids,
    is_eligible,
    mailbox_path,
)


def mailbox(id, role=None, parent_id=None, name=None):
    return Mailbox(id=id, name=name or id, parent_id=parent_id, role=role, total_emails=0)


SYSTEM = [
    mailbox("inbox", "inbox"),
    mailbox("sent", "sent"),
    mailbox("archive", "archive"),
    mailbox("spam", "junk"),
    mailbox("trash", "trash"),
    mailbox("drafts", "drafts"),
]


def test_excludes_junk_trash_and_drafts_by_role():
    assert excluded_mailbox_ids(SYSTEM) == {"spam", "trash", "drafts"}


def test_excludes_scheduled_when_present():
    mailboxes = SYSTEM + [mailbox("later", "scheduled")]
    assert excluded_mailbox_ids(mailboxes) == {"spam", "trash", "drafts", "later"}


def test_excludes_folders_nested_under_excluded_mailboxes():
    mailboxes = SYSTEM + [
        mailbox("old", parent_id="trash"),
        mailbox("older", parent_id="old"),
        mailbox("projects", parent_id="inbox"),
    ]
    assert excluded_mailbox_ids(mailboxes) == {"spam", "trash", "drafts", "old", "older"}


def test_excludes_by_role_not_name():
    mailboxes = [m for m in SYSTEM if m.id != "spam"] + [
        mailbox("x1", "junk", name="Courrier indésirable"),
        mailbox("x2", name="Spam"),
    ]
    excluded = excluded_mailbox_ids(mailboxes)
    assert "x1" in excluded
    assert "x2" not in excluded


def test_fails_when_an_excluded_role_is_missing():
    with pytest.raises(MissingMailboxRoleError, match="trash"):
        excluded_mailbox_ids([m for m in SYSTEM if m.role != "trash"])


def test_email_in_any_excluded_mailbox_is_ineligible():
    excluded = frozenset({"trash", "spam"})
    assert is_eligible({"inbox": True}, excluded)
    assert is_eligible({"inbox": True, "archive": True}, excluded)
    assert not is_eligible({"inbox": True, "trash": True}, excluded)
    assert not is_eligible({"spam": True}, excluded)


def test_email_in_no_mailbox_is_ineligible():
    assert not is_eligible({}, frozenset({"trash"}))


def test_mailbox_path_joins_ancestors():
    mailboxes = [mailbox("a", name="Work"), mailbox("b", parent_id="a", name="Clients")]
    by_id = {m.id: m for m in mailboxes}
    assert mailbox_path(by_id["b"], by_id) == "Work/Clients"
