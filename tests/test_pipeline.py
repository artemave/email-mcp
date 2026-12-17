from email_gateway.pipeline import EmailText, apply_rules


def test_redacted_text_is_published():
    outcome = apply_rules(EmailText("Hi", "the wifi password is hunter22", automated=False))
    assert outcome.published
    assert outcome.body == "the wifi password is [password removed]"


def test_quarantined_email_publishes_nothing():
    outcome = apply_rules(EmailText("Hi", "Here are your backup codes", automated=False))
    assert not outcome.published
    assert outcome.body is None


def test_email_text_from_jmap_normalises_subject_and_body():
    email = {
        "subject": "Code\u200b: １２３",
        "textBody": [{"partId": "1", "type": "text/html"}],
        "bodyValues": {"1": {"value": "<p>Hello</p>"}},
        "headers": [{"name": "List-Unsubscribe", "value": "<mailto:x@y>"}],
        "from": [{"email": "news@example.com"}],
    }
    assert EmailText.from_jmap(email) == EmailText("Code: 123", "Hello", automated=True)
