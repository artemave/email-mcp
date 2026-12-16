import pytest

from email_gateway.rules import analyse, redact


def redacted_body(body, subject="Hello", automated=False):
    analysis = analyse(subject, body, automated)
    return redact(body, analysis.body), analysis


@pytest.mark.parametrize(
    "body, expected",
    [
        ("Your verification code is 483920.", "Your verification code is [code removed]."),
        ("Code: 483 920", "Code: [code removed]"),
        ("G-123456 is your Google verification code", "[code removed] is your Google verification code"),
        ("Use code\n\n7Q4ZK2\n\nto sign in", "Use code\n\n[code removed]\n\nto sign in"),
        ("Votre code de vérification : 551204", "Votre code de vérification : [code removed]"),
        ("Ваш код подтверждения: 9921", "Ваш код подтверждения: [code removed]"),
        ("Одноразовый пароль 4471 для входа", "Одноразовый пароль [code removed] для входа"),
    ],
)
def test_codes_near_authentication_words_are_redacted(body, expected):
    assert redacted_body(body)[0] == expected


@pytest.mark.parametrize(
    "body",
    [
        "Your order 48392011 has shipped and will arrive on Tuesday.",
        "Call me on 020 7946 0018 tomorrow.",
        "The meeting is in room 4120.",
        "Total: 1,234.56 EUR",
    ],
)
def test_numbers_without_authentication_words_are_kept(body):
    text, analysis = redacted_body(body)
    assert text == body
    assert analysis.decision == "SAFE"


@pytest.mark.parametrize(
    "body, expected",
    [
        ("Login: artem\nPassword: Tr0ub4dor&3", "Login: artem\nPassword: [password removed]"),
        ("the wifi password is hunter22", "the wifi password is [password removed]"),
        ("Mot de passe : soleil2019", "Mot de passe : [password removed]"),
        ("пароль — кошка123", "пароль — [password removed]"),
    ],
)
def test_labelled_passwords_are_redacted(body, expected):
    assert redacted_body(body)[0] == expected


@pytest.mark.parametrize(
    "secret",
    [
        "AKIAIOSFODNN7EXAMPLE",
        "ghp_" + "a" * 36,
        "sk-ant-api03-" + "x" * 30,
        "xoxb-1234567890-abcdefghij",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N",
    ],
)
def test_known_key_formats_are_redacted(secret):
    assert redacted_body(f"here you go: {secret} thanks")[0] == "here you go: [secret removed] thanks"


def test_labelled_secrets_are_redacted():
    assert redacted_body("API_KEY=9f8e7d6c5b4a39281706")[0] == "API_KEY=[secret removed]"


@pytest.mark.parametrize(
    "body, reason",
    [
        ("Here are your backup codes: 1234-5678 8765-4321", "recovery codes"),
        ("Voici vos codes de récupération", "recovery codes"),
        ("Сохраните резервные коды", "recovery codes"),
        ("Write down your secret recovery phrase", "seed phrase"),
        ("-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjE=", "private key"),
    ],
)
def test_durable_secrets_quarantine_the_email(body, reason):
    analysis = analyse("Hello", body, automated=False)
    assert reason in analysis.quarantine
    assert analysis.decision == "QUARANTINE"


def test_reset_link_is_removed_but_host_is_kept():
    body = "Reset here: https://example.com/password/reset?token=abc123def456ghi789 thanks"
    text, analysis = redacted_body(body)
    assert text == "Reset here: [link removed: example.com] thanks"
    assert analysis.decision == "REDACT"


def test_link_with_token_and_auth_word_is_removed_even_from_a_person():
    body = "try this https://app.example.com/magic/9a8b7c6d5e4f3a2b1c0d"
    assert redacted_body(body)[0] == "try this [link removed: app.example.com]"


def test_shared_document_from_a_person_is_kept():
    body = "Notes: https://docs.google.com/document/d/1A2b3C4d5E6f7G8h9I0jKlMnOpQ/edit"
    text, analysis = redacted_body(body)
    assert text == body
    assert analysis.decision == "SAFE"


def test_tracking_link_from_automated_sender_is_removed():
    body = "Read more <https://click.news.example.com/ls/click?upn=Xk29Ab8sLq0PzR7t>"
    text = redacted_body(body, automated=True)[0]
    assert text == "Read more <[link removed: click.news.example.com]>"


def test_plain_link_from_automated_sender_is_kept():
    body = "Read the post at https://blog.example.com/2025/12/new-release"
    assert redacted_body(body, automated=True)[0] == body


def test_all_links_in_automated_authentication_emails_are_removed():
    body = "Click https://ex.co/r/Ab3 to continue"
    text, analysis = redacted_body(body, subject="Reset your password", automated=True)
    assert text == "Click [link removed: ex.co] to continue"
    assert analysis.decision == "REDACT"


def test_authentication_email_without_a_located_secret_is_quarantined():
    analysis = analyse("Your sign-in code", "Open the app to see it.", automated=True)
    assert analysis.quarantine == ["authentication email without a located secret"]


def test_order_confirmation_is_not_an_authentication_email():
    analysis = analyse("Order confirmation #1234", "Thanks for your order.", automated=True)
    assert analysis.decision == "SAFE"


def test_codes_in_the_subject_are_redacted():
    analysis = analyse("483920 is your Instagram code", "", automated=True)
    assert redact("483920 is your Instagram code", analysis.subject) == (
        "[code removed] is your Instagram code"
    )
    assert analysis.decision == "REDACT"


@pytest.mark.parametrize(
    "body, expected",
    [
        ("Your confirmation code is below\n\nKP7-M2T\n\nThanks", "Your confirmation code is below\n\n[code removed]\n\nThanks"),
        ("enter the following code:\n\nCF-HSNLFB\n\nIf you", "enter the following code:\n\n[code removed]\n\nIf you"),
        ("Your email verification code is NCKKWG.", "Your email verification code is [code removed]."),
    ],
)
def test_dashed_and_letter_only_codes(body, expected):
    assert redacted_body(body)[0] == expected


def test_short_mixed_code_near_keyword():
    body = "Here's the verification code you need:\n\nU9F6\n\nThanks"
    assert redacted_body(body)[0] == "Here's the verification code you need:\n\n[code removed]\n\nThanks"


def test_long_labelled_access_code():
    body = "enter the security code: 7B1D3E9A40C54F2E8D6A1B0C9E7F3A215"
    assert redacted_body(body)[0] == "enter the security code: [code removed]"


@pytest.mark.parametrize(
    "url",
    [
        "https://account.example.com/#verify/verification-code/083d01d7-894a-46cd-954a-cc89688ecf78",
        "https://connect.example.com/express/MnDaHjPaTymG#email_confirm",
        "https://haskell.example.com/verify-email/3990/oRKhRaJrph",
    ],
)
def test_tokens_in_fragments_and_letter_only_tokens(url):
    body = f"Please verify your email by following this URL: {url}"
    assert "[link removed" in redacted_body(body)[0]


def test_bare_verification_subject_is_an_authentication_email():
    analysis = analyse("Mojang email verification U9F6", "", automated=True)
    assert analysis.decision == "REDACT"


def test_code_is_followed_by_ordinary_word_is_kept():
    assert redacted_body("the code is ready for review")[0] == "the code is ready for review"


def test_postal_code_is_not_a_code_keyword():
    body = "Code postal : 74200\nVille : Paris"
    text, analysis = redacted_body(body)
    assert text == body
    assert analysis.decision == "SAFE"


def test_confirmation_code_subject_is_an_authentication_email():
    analysis = analyse("Slack confirmation code", "See the app.", automated=True)
    assert analysis.decision == "QUARANTINE"


def test_short_token_in_activation_link_is_removed():
    body = "To activate your account, click http://en.example.com/accounts/activate/me%40x.com/157ebd32ec"
    assert redacted_body(body)[0] == "To activate your account, click [link removed: en.example.com]"


def test_token_link_in_email_asking_to_confirm_address_is_removed():
    body = "Click the link below to confirm your email address: https://www.example.co.uk/val/05cf1e43f69304c9"
    assert redacted_body(body)[0] == (
        "Click the link below to confirm your email address: [link removed: www.example.co.uk]"
    )


@pytest.mark.parametrize(
    "body, expected",
    [
        ("le mot de passe c'est soleil99", "le mot de passe c'est [password removed]"),
        ("пароль это кошка123", "пароль это [password removed]"),
    ],
)
def test_conversational_password_phrasing(body, expected):
    assert redacted_body(body)[0] == expected


def test_unparseable_link_is_removed():
    assert redacted_body("see http://[broken/path")[0] == "see [link removed]"


def test_findings_covering_the_same_text_produce_one_redaction():
    body = "password: https://x.example.com/reset?token=abc123def456ghi789"
    assert redacted_body(body)[0] == "password: [password removed]"
