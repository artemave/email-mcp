import argparse
import os
import sys
import time
from collections import Counter
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path

from email_gateway import llama_server
from email_gateway.archive import Archive
from email_gateway.classifier import Classifier, Review
from email_gateway.demo import write_demo_archive
from email_gateway.fetch import fetch_pending, start_import
from email_gateway.history import import_history
from email_gateway.jmap import FASTMAIL_SESSION_URL, JmapClient
from email_gateway.mailboxes import excluded_mailbox_ids, fetch_mailboxes, mailbox_path
from email_gateway.pipeline import EmailText, Outcome, apply_classifier, apply_rules
from email_gateway.rawstore import RawStore
from email_gateway.scope import Scope, parse_window, utc_date
from email_gateway.server import serve
from email_gateway.sync import Sync
from email_gateway.syncstate import SyncState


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


class LazyClassifier:
    """Starts llama-server the first time an email needs the model."""

    def __init__(self, stack: ExitStack, model: Path, threads: int | None, gpu: bool):
        self._stack, self._model, self._threads, self._gpu = stack, model, threads, gpu
        self._classifier: Classifier | None = None

    def review(self, subject: str, body: str) -> Review:
        if self._classifier is None:
            url = self._stack.enter_context(
                llama_server.running(str(self._model), self._threads, self._gpu)
            )
            self._classifier = Classifier(url)
        return self._classifier.review(subject, body)


def cmd_sync(args: argparse.Namespace) -> None:
    state = SyncState(args.state)
    archive = Archive(args.archive)
    try:
        if state.get("received_after") is None:
            received_after = ""
            if args.history is not None:
                received_after = utc_date(datetime.now(UTC) - parse_window(args.history))
            state.set("received_after", received_after)
        elif args.history is not None:
            sys.exit("--history applies only to the first sync; this archive already has a scope")

        while True:
            with ExitStack() as stack:
                classifier = LazyClassifier(stack, args.model, args.threads, args.gpu)
                decisions: Counter[str] = Counter()

                def classify(text: EmailText) -> Outcome:
                    return apply_classifier(apply_rules(text), classifier)

                def report(_email_id: str, decision: str) -> None:
                    decisions[decision] += 1
                    print(f"\r{sum(decisions.values())} classified: {dict(decisions)}",
                          end="", file=sys.stderr)

                sync = Sync(connect(), archive, state, classify, args.limit, report)
                complete = sync.run()
            print(f"\n{'sync complete' if complete else 'stopped at --limit'}; "
                  f"archive totals: {state.counts()}", file=sys.stderr)
            if args.interval is None:
                return
            time.sleep(args.interval)
    finally:
        archive.close()
        state.close()


def cmd_import_history(args: argparse.Namespace) -> None:
    if not args.raw.exists():
        sys.exit(f"{args.raw} does not exist")
    raw = RawStore(args.raw)
    state = SyncState(args.state)
    archive = Archive(args.archive)
    decisions: Counter[str] = Counter()

    def report(_email_id: str, decision: str) -> None:
        decisions[decision] += 1
        if sum(decisions.values()) % 1000 == 0:
            print(f"\r{sum(decisions.values())} checked: {dict(decisions)}", end="", file=sys.stderr)

    try:
        import_history(raw, archive, state, report)
    finally:
        archive.close()
        state.close()
        raw.close()
    print(f"\nhistory imported: {dict(decisions)}", file=sys.stderr)


def cmd_demo_archive(args: argparse.Namespace) -> None:
    print(f"demo archive written: {dict(write_demo_archive(args.archive))}")


def cmd_serve(args: argparse.Namespace) -> None:
    serve(args.archive, args.host, args.port, args.public_url, os.environ["EMAIL_GATEWAY_TOKEN"])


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

    sync = commands.add_parser(
        "sync", help="Classify eligible emails into the searchable archive and keep it in sync"
    )
    sync.add_argument("--state", type=Path, required=True, help="Private sync state database")
    sync.add_argument("--archive", type=Path, required=True, help="Published archive database")
    sync.add_argument("--model", type=Path, required=True, help="GGUF model for llama-server")
    sync.add_argument("--threads", type=int, help="CPU threads for the model")
    sync.add_argument("--gpu", action="store_true", help="Run the model on the GPU")
    sync.add_argument("--limit", type=int, help="Classify at most this many emails per pass")
    sync.add_argument(
        "--history",
        help="First sync only: limit the archive to emails received within this window, "
        "e.g. 2y, 18m or 90d (default: everything)",
    )
    sync.add_argument("--interval", type=int, help="Repeat every this many seconds")
    sync.set_defaults(func=cmd_sync)

    history = commands.add_parser(
        "import-history",
        help="Publish the raw store's emails from before the sync's history cutoff, "
        "checked by the rules without the model",
    )
    history.add_argument("--raw", type=Path, required=True, help="Raw store from fetch")
    history.add_argument("--state", type=Path, required=True, help="Private sync state database")
    history.add_argument("--archive", type=Path, required=True, help="Published archive database")
    history.set_defaults(func=cmd_import_history)

    demo = commands.add_parser(
        "demo-archive", help="Write an archive of fictional emails, for testing a deployment"
    )
    demo.add_argument("--archive", type=Path, required=True, help="New archive file to create")
    demo.set_defaults(func=cmd_demo_archive)

    serve_ = commands.add_parser(
        "serve",
        help="Serve the archive read-only over MCP (Streamable HTTP), signing clients in "
        "with the token in EMAIL_GATEWAY_TOKEN",
    )
    serve_.add_argument("--archive", type=Path, required=True, help="Published archive database")
    serve_.add_argument("--host", default="127.0.0.1", help="Address to listen on")
    serve_.add_argument("--port", type=int, default=8000, help="Port to listen on")
    serve_.add_argument(
        "--public-url",
        required=True,
        help="The URL clients reach the server at, without /mcp, e.g. https://email-mcp.example.ts.net",
    )
    serve_.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    args.func(args)
