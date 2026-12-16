from datetime import timedelta

import pytest

from email_gateway.scope import Scope, parse_window


@pytest.mark.parametrize(
    "value, days", [("90d", 90), ("18m", 540), ("2y", 730), ("0d", 0)]
)
def test_parse_window(value, days):
    assert parse_window(value) == timedelta(days=days)


@pytest.mark.parametrize("value", ["2", "y", "2w", "-1y", "1.5y", " 2y"])
def test_parse_window_rejects_malformed_values(value):
    with pytest.raises(ValueError, match="history window"):
        parse_window(value)


def test_query_filter_without_cutoff_only_excludes_mailboxes():
    scope = Scope(frozenset({"trash", "spam"}))
    assert scope.query_filter() == {
        "operator": "NOT",
        "conditions": [{"inMailbox": "spam"}, {"inMailbox": "trash"}],
    }


def test_query_filter_with_cutoff_adds_received_after():
    scope = Scope(frozenset({"trash"}), "2024-12-16T00:00:00Z")
    assert scope.query_filter() == {
        "operator": "AND",
        "conditions": [
            {"operator": "NOT", "conditions": [{"inMailbox": "trash"}]},
            {"after": "2024-12-16T00:00:00Z"},
        ],
    }


def test_includes_checks_mailboxes_and_cutoff():
    scope = Scope(frozenset({"trash"}), "2024-12-16T00:00:00Z")
    assert scope.includes({"mailboxIds": {"inbox": True}, "receivedAt": "2025-01-01T09:00:00Z"})
    assert not scope.includes({"mailboxIds": {"inbox": True}, "receivedAt": "2023-01-01T09:00:00Z"})
    assert not scope.includes({"mailboxIds": {"trash": True}, "receivedAt": "2025-01-01T09:00:00Z"})


def test_includes_compares_dates_not_strings():
    scope = Scope(frozenset(), "2024-12-16T00:00:00Z")
    assert scope.includes({"mailboxIds": {"inbox": True}, "receivedAt": "2024-12-16T00:00:00.5Z"})


def test_includes_everything_eligible_without_cutoff():
    scope = Scope(frozenset({"trash"}))
    assert scope.includes({"mailboxIds": {"inbox": True}, "receivedAt": "2006-01-27T12:53:18Z"})
