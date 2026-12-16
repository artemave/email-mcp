import pytest

from email_gateway.senders import is_automated


def email(sender="friend@example.com", **headers):
    return {
        "from": [{"name": None, "email": sender}],
        "headers": [{"name": k.replace("_", "-"), "value": v} for k, v in headers.items()],
    }


def test_person_is_not_automated():
    assert not is_automated(email())


@pytest.mark.parametrize(
    "headers",
    [
        {"List-Unsubscribe": "<mailto:u@example.com>"},
        {"Auto-Submitted": "auto-generated"},
        {"Precedence": " Bulk"},
        {"Feedback-ID": "1:2:3"},
    ],
)
def test_automated_headers(headers):
    assert is_automated(email(**headers))


def test_auto_submitted_no_is_not_automated():
    assert not is_automated(email(**{"Auto-Submitted": "no"}))


@pytest.mark.parametrize(
    "sender",
    [
        "noreply@x.com",
        "no-reply@x.com",
        "no_reply@email.x.com",
        "do_not_reply@x.com",
        "nepasrepondre@x.fr",
        "registration@x.co.uk",
        "notifications@x.com",
    ],
)
def test_automated_sender_addresses(sender):
    assert is_automated(email(sender))


def test_sender_name_merely_starting_like_a_keyword_is_not_automated():
    assert not is_automated(email("information.desk.person@x.com".replace(".", "", 1)))
