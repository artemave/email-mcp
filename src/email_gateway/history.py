from collections.abc import Callable

from email_gateway.archive import Archive
from email_gateway.pipeline import EmailText, apply_rules
from email_gateway.rawstore import RawStore
from email_gateway.sync import archived_email
from email_gateway.syncstate import SyncState


class NoHistoryError(Exception):
    pass


def import_history(
    raw: RawStore,
    archive: Archive,
    state: SyncState,
    on_email: Callable[[str, str], None] = lambda _id, _decision: None,
) -> None:
    """Publishes the raw store's emails from before the sync's history cutoff, checked by the rules alone.

    The sync then covers all mail. Dropping its JMAP position makes its next run re-list every
    email, which removes or updates anything deleted or moved since the raw store was fetched.
    """
    cutoff = state.get("received_after")
    if not cutoff:
        raise NoHistoryError("This sync has no history cutoff: it already covers all mail")
    processed = state.processed_ids()
    for email in raw.emails_received_until(cutoff):
        if email["id"] in processed:
            continue
        outcome = apply_rules(EmailText.from_jmap(email))
        if outcome.published:
            archive.publish(archived_email(email, outcome))
        state.record(email["id"], outcome.decision, outcome.quarantine)
        on_email(email["id"], outcome.decision)
    state.set("received_after", "")
    state.delete("email_state")
