import re

AUTOMATED_HEADERS = frozenset(
    {
        "list-unsubscribe", "list-id", "x-auto-response-suppress", "feedback-id", "x-ses-outgoing",
        "x-mailgun-sid", "x-sg-eid", "x-mc-user", "x-campaign", "x-mailer-sid",
    }
)  # fmt: skip
AUTOMATED_LOCAL_PART = re.compile(
    r"^(?:no[-_.]?reply|do[-_.]?not[-_.]?reply|ne[-_.]?pas[-_.]?repondre|notifications?|notify"
    r"|alerts?|info|support|security|accounts?|verify|verification|auth|login|mailer-daemon"
    r"|bounces?|news(?:letter)?|hello|team|registration|register|signup|welcome|webmaster"
    r"|membership|subscri\w*|robot|system|mailer|automated|autocreate)\b",
    re.IGNORECASE,
)


def is_automated(email: dict) -> bool:
    headers = {h["name"].lower(): h["value"].strip().lower() for h in email["headers"]}
    if AUTOMATED_HEADERS & headers.keys():
        return True
    if headers.get("auto-submitted", "no") != "no":
        return True
    if headers.get("precedence") in ("bulk", "list", "junk", "auto_reply"):
        return True
    return any(
        AUTOMATED_LOCAL_PART.match(sender["email"].split("@")[0])
        for sender in (email["from"] or [])
        if sender.get("email")
    )
