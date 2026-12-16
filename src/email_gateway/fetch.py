from collections.abc import Callable

from email_gateway.jmap import JmapClient
from email_gateway.rawstore import RawStore
from email_gateway.scope import Scope

QUERY_PAGE_SIZE = 1000
BODY_BATCH_SIZE = 50

EMAIL_PROPERTIES = [
    "id",
    "blobId",
    "threadId",
    "mailboxIds",
    "keywords",
    "size",
    "receivedAt",
    "sentAt",
    "messageId",
    "inReplyTo",
    "references",
    "sender",
    "from",
    "to",
    "cc",
    "bcc",
    "replyTo",
    "subject",
    "headers",
    "hasAttachment",
    "textBody",
    "htmlBody",
    "bodyValues",
]


class QueryChangedError(Exception):
    pass


def enumerate_ids(client: JmapClient, scope: Scope) -> list[str]:
    ids: list[str] = []
    query_state = None
    while True:
        result = client.call(
            "Email/query",
            {
                "filter": scope.query_filter(),
                "sort": [{"property": "receivedAt", "isAscending": True}],
                "collapseThreads": False,
                "position": len(ids),
                "limit": QUERY_PAGE_SIZE,
                "calculateTotal": True,
            },
        )
        if query_state is None:
            query_state = result["queryState"]
        elif result["queryState"] != query_state:
            raise QueryChangedError("Mailbox changed during enumeration; run fetch again")
        ids.extend(result["ids"])
        if not result["ids"] or len(ids) >= result["total"]:
            return ids


def start_import(client: JmapClient, store: RawStore, scope: Scope) -> None:
    # Captured before enumeration so later Email/changes catches anything that moves meanwhile.
    state = {"email_state": client.call("Email/get", {"ids": [], "properties": ["id"]})["state"]}
    if scope.received_after is not None:
        state["received_after"] = scope.received_after
    store.start_import(state, enumerate_ids(client, scope))


def fetch_pending(
    client: JmapClient,
    store: RawStore,
    scope: Scope,
    limit: int | None,
    on_batch: Callable[[int, int], None],
) -> None:
    batch_size = min(BODY_BATCH_SIZE, client.session.max_objects_in_get)
    processed = 0
    while limit is None or processed < limit:
        ids = store.pending_ids(batch_size if limit is None else min(batch_size, limit - processed))
        if not ids:
            return

        metadata = client.call(
            "Email/get", {"ids": ids, "properties": ["mailboxIds", "receivedAt"]}
        )
        included = [e["id"] for e in metadata["list"] if scope.includes(e)]

        emails = []
        if included:
            result = client.call(
                "Email/get",
                {
                    "ids": included,
                    "properties": EMAIL_PROPERTIES,
                    "fetchTextBodyValues": True,
                    "fetchHTMLBodyValues": True,
                },
            )
            emails = [e for e in result["list"] if scope.includes(e)]

        store.save(emails, ids)
        processed += len(ids)
        on_batch(len(emails), len(ids) - len(emails))
