import argparse
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from email_gateway.fetch import fetch_pending, start_import
from email_gateway.jmap import FASTMAIL_SESSION_URL, JmapClient
from email_gateway.mailboxes import excluded_mailbox_ids, fetch_mailboxes, mailbox_path
from email_gateway.rawstore import RawStore
from email_gateway.scope import Scope, parse_window, utc_date


def connect() -> JmapClient:
    return JmapClient.connect(
        os.environ.get("JMAP_SESSION_URL", FASTMAIL_SESSION_URL), os.environ["JMAP_TOKEN"]
    )


def cmd_mailboxes(_args: argparse.Namespace) -> None:
    mailboxes = fetch_mailboxes(connect())
    excluded = excluded_mailbox_ids(mailboxes)
    by_id = {m.id: m for m in mailboxes}
    rows = sorted((mailbox_path(m, by_id), m) for m in mailboxes)
    for path, m in rows:
        marker = "EXCLUDED" if m.id in excluded else "included"
        print(f"{marker:9} {m.role or '':10} {m.total_emails:>8}  {path}")


def cmd_fetch(args: argparse.Namespace) -> None:
    client = connect()
    excluded = excluded_mailbox_ids(fetch_mailboxes(client))
    store = RawStore(args.db)
    try:
        if store.get_state("email_state") is None:
            received_after = None
            if args.history is not None:
                received_after = utc_date(datetime.now(UTC) - parse_window(args.history))
            scope = Scope(excluded, received_after)
            print(
                f"Enumerating emails received after {received_after or 'the beginning'}...",
                file=sys.stderr,
            )
            start_import(client, store, scope)
        elif args.history is not None:
            sys.exit("--history applies only when an import starts; this import is already underway")
        else:
            scope = Scope(excluded, store.get_state("received_after"))

        def report(saved: int, dropped: int) -> None:
            print(
                f"saved {saved}, dropped {dropped}; "
                f"total {store.count_emails()}, pending {store.count_pending()}",
                file=sys.stderr,
            )

        fetch_pending(client, store, scope, args.limit, report)
    finally:
        store.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="email-gateway")
    commands = parser.add_subparsers(required=True)

    mailboxes = commands.add_parser("mailboxes", help="List mailboxes and whether they are excluded")
    mailboxes.set_defaults(func=cmd_mailboxes)

    fetch = commands.add_parser("fetch", help="Import eligible emails into a private raw store")
    fetch.add_argument("--db", type=Path, required=True, help="Path to the raw store")
    fetch.add_argument("--limit", type=int, help="Fetch at most this many emails in this run")
    fetch.add_argument(
        "--history",
        help="Only import emails received within this window before the import starts, "
        "e.g. 2y, 18m or 90d (default: everything)",
    )
    fetch.set_defaults(func=cmd_fetch)

    args = parser.parse_args(argv)
    args.func(args)
