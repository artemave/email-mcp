import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

from email_gateway.archive import Address, Archive, ArchivedEmail
from email_gateway.fetch import EMAIL_PROPERTIES, enumerate_ids
from email_gateway.jmap import JmapClient, JmapMethodError
from email_gateway.mailboxes import excluded_mailbox_ids, fetch_mailboxes, mailbox_path
from email_gateway.normalize import normalize_text
from email_gateway.pipeline import EmailText, Outcome
from email_gateway.rules import analyse
from email_gateway.scope import Scope
from email_gateway.syncstate import SyncState

CHANGES_PAGE_SIZE = 500
BODY_BATCH_SIZE = 50

Classify = Callable[[EmailText], Outcome]


@dataclass
class Triage:
    remove: list[str] = field(default_factory=list)
    update: dict[str, list[str]] = field(default_factory=dict)
    fetch: list[str] = field(default_factory=list)


def triage(metadata: list[dict], requested: list[str], scope: Scope, processed: set[str]) -> Triage:
    """Decides, from current mailboxes and dates, what to do with each requested email."""
    result = Triage()
    found = {m["id"]: m for m in metadata}
    for email_id in requested:
        email = found.get(email_id)
        if email is None or not scope.includes(email):
            result.remove.append(email_id)
        elif email_id in processed:
            result.update[email_id] = sorted(email["mailboxIds"])
        else:
            result.fetch.append(email_id)
    return result


def merge_changes(pages: list[dict]) -> tuple[list[str], list[str]]:
    """Ids to re-examine and ids destroyed, across Email/changes pages, in first-seen order."""
    destroyed = list(dict.fromkeys(i for p in pages for i in p["destroyed"]))
    gone = set(destroyed)
    changed = [
        i for i in dict.fromkeys(i for p in pages for i in p["created"] + p["updated"])
        if i not in gone
    ]
    return changed, destroyed


def archived_email(email: dict, outcome: Outcome) -> ArchivedEmail:
    recipients = (email.get("to") or []) + (email.get("cc") or []) + (email.get("bcc") or [])
    return ArchivedEmail(
        id=email["id"],
        thread_id=email["threadId"],
        received_at=email["receivedAt"],
        sent_at=email.get("sentAt"),
        sender=safe_addresses(email.get("from") or []),
        recipients=safe_addresses(recipients),
        subject=outcome.subject,
        body=outcome.body,
        mailbox_ids=sorted(email["mailboxIds"]),
        redacted=outcome.decision == "REDACT",
    )


def safe_addresses(addresses: list[dict]) -> list[Address]:
    """Display names are free text, so a name the rules find anything in is dropped."""
    result = []
    for a in addresses:
        name = normalize_text(a.get("name") or "") or None
        if name is not None:
            analysis = analyse(name, "", automated=False)
            if analysis.subject or analysis.quarantine:
                name = None
        result.append(Address(name, a["email"]))
    return result


class Sync:
    def __init__(
        self,
        client: JmapClient,
        archive: Archive,
        state: SyncState,
        classify: Classify,
        limit: int | None = None,
        on_email: Callable[[str, str], None] = lambda _id, _decision: None,
    ):
        self.client = client
        self.archive = archive
        self.state = state
        self.classify = classify
        self.limit = limit
        self.on_email = on_email
        self.classified = 0

    def run(self) -> bool:
        """One pass. Returns False if the limit stopped it before everything was processed."""
        mailboxes = fetch_mailboxes(self.client)
        excluded = excluded_mailbox_ids(mailboxes)
        by_id = {m.id: m for m in mailboxes}
        self.archive.set_mailboxes(
            {m.id: mailbox_path(m, by_id) for m in mailboxes if m.id not in excluded}
        )
        scope = Scope(excluded, self.state.get("received_after") or None)
        excluded_key = json.dumps(sorted(excluded))

        since = self.state.get("email_state")
        changes = None
        if since is not None and self.state.get("excluded_mailboxes") == excluded_key:
            changes = self._changes(since)

        if changes is None:
            new_state = self._current_email_state()
            ids = list(reversed(enumerate_ids(self.client, scope)))
            known = self.archive.ids() | self.state.processed_ids()
            self._remove(sorted(known - set(ids)))
        else:
            new_state, ids, destroyed = changes
            self._remove(destroyed)

        complete = self._handle(ids, scope)
        if complete:
            self.state.set("email_state", new_state)
            self.state.set("excluded_mailboxes", excluded_key)
        return complete

    def _changes(self, since: str) -> tuple[str, list[str], list[str]] | None:
        pages = []
        state = since
        try:
            while True:
                page = self.client.call(
                    "Email/changes", {"sinceState": state, "maxChanges": CHANGES_PAGE_SIZE}
                )
                pages.append(page)
                state = page["newState"]
                if not page["hasMoreChanges"]:
                    break
        except JmapMethodError as error:
            if error.type == "cannotCalculateChanges":
                return None
            raise
        changed, destroyed = merge_changes(pages)
        return state, changed, destroyed

    def _current_email_state(self) -> str:
        return self.client.call("Email/get", {"ids": [], "properties": ["id"]})["state"]

    def _handle(self, ids: list[str], scope: Scope) -> bool:
        processed = self.state.processed_ids()
        for chunk in _batches(ids, self.client.session.max_objects_in_get):
            metadata = self.client.call(
                "Email/get", {"ids": chunk, "properties": ["mailboxIds", "receivedAt"]}
            )
            plan = triage(metadata["list"], chunk, scope, processed)
            self._remove(plan.remove)
            for email_id, mailbox_ids in plan.update.items():
                self.archive.set_mailbox_ids(email_id, mailbox_ids)

            fetch = plan.fetch
            if self.limit is not None:
                fetch = fetch[: max(0, self.limit - self.classified)]
            body_batch = min(BODY_BATCH_SIZE, self.client.session.max_objects_in_get)
            for batch in _batches(fetch, body_batch):
                self._classify_batch(batch, scope)
            if len(fetch) < len(plan.fetch):
                return False
        return True

    def _classify_batch(self, ids: list[str], scope: Scope) -> None:
        result = self.client.call(
            "Email/get",
            {
                "ids": ids,
                "properties": EMAIL_PROPERTIES,
                "fetchTextBodyValues": True,
                "fetchHTMLBodyValues": True,
            },
        )
        for email in result["list"]:
            if not scope.includes(email):
                continue
            outcome = self.classify(EmailText.from_jmap(email))
            if outcome.published:
                self.archive.publish(archived_email(email, outcome))
            self.state.record(email["id"], outcome.decision, outcome.quarantine)
            self.classified += 1
            self.on_email(email["id"], outcome.decision)

    def _remove(self, ids: list[str]) -> None:
        if ids:
            self.archive.remove(ids)
            self.state.forget(ids)


def _batches(items: list[str], size: int) -> Iterator[list[str]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]
