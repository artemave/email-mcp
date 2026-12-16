from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from email_gateway.jmap import JmapClient

REQUIRED_EXCLUDED_ROLES = frozenset({"junk", "trash", "drafts"})
EXCLUDED_ROLES = REQUIRED_EXCLUDED_ROLES | {"scheduled"}


class MissingMailboxRoleError(Exception):
    pass


@dataclass(frozen=True)
class Mailbox:
    id: str
    name: str
    parent_id: str | None
    role: str | None
    total_emails: int


def fetch_mailboxes(client: JmapClient) -> list[Mailbox]:
    result = client.call(
        "Mailbox/get",
        {"ids": None, "properties": ["id", "name", "parentId", "role", "totalEmails"]},
    )
    return [
        Mailbox(
            id=m["id"],
            name=m["name"],
            parent_id=m["parentId"],
            role=m["role"],
            total_emails=m["totalEmails"],
        )
        for m in result["list"]
    ]


def excluded_mailbox_ids(mailboxes: list[Mailbox]) -> frozenset[str]:
    """Mailboxes with an excluded role, plus every folder nested beneath them."""
    missing = REQUIRED_EXCLUDED_ROLES - {m.role for m in mailboxes}
    if missing:
        raise MissingMailboxRoleError(f"No mailbox with role(s): {', '.join(sorted(missing))}")

    children = defaultdict(list)
    for m in mailboxes:
        children[m.parent_id].append(m.id)

    excluded = set()
    stack = [m.id for m in mailboxes if m.role in EXCLUDED_ROLES]
    while stack:
        mailbox_id = stack.pop()
        excluded.add(mailbox_id)
        stack.extend(children[mailbox_id])
    return frozenset(excluded)


def is_eligible(mailbox_ids: Iterable[str], excluded: frozenset[str]) -> bool:
    ids = set(mailbox_ids)
    return bool(ids) and ids.isdisjoint(excluded)


def mailbox_path(mailbox: Mailbox, by_id: dict[str, Mailbox]) -> str:
    parts = [mailbox.name]
    while mailbox.parent_id is not None:
        mailbox = by_id[mailbox.parent_id]
        parts.append(mailbox.name)
    return "/".join(reversed(parts))
