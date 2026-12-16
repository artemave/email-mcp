import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from email_gateway.mailboxes import is_eligible

WINDOW = re.compile(r"^(\d+)([dmy])$")
WINDOW_UNIT_DAYS = {"d": 1, "m": 30, "y": 365}


def parse_window(value: str) -> timedelta:
    match = WINDOW.match(value)
    if not match:
        raise ValueError(f"Invalid history window {value!r}; expected e.g. 2y, 18m or 90d")
    return timedelta(days=int(match[1]) * WINDOW_UNIT_DAYS[match[2]])


def utc_date(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class Scope:
    """Which emails an import covers: none from excluded mailboxes, none received before the cutoff."""

    excluded_mailboxes: frozenset[str]
    received_after: str | None = None

    def query_filter(self) -> dict:
        not_excluded = {
            "operator": "NOT",
            "conditions": [{"inMailbox": i} for i in sorted(self.excluded_mailboxes)],
        }
        if self.received_after is None:
            return not_excluded
        return {"operator": "AND", "conditions": [not_excluded, {"after": self.received_after}]}

    def includes(self, email: dict) -> bool:
        if not is_eligible(email["mailboxIds"], self.excluded_mailboxes):
            return False
        return self.received_after is None or datetime.fromisoformat(
            email["receivedAt"]
        ) > datetime.fromisoformat(self.received_after)
