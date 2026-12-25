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
        "Pickup code: 5821\nCollect it within 7 days. Opening hours: 8:00-20:00.",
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
        ("*Mot de passe :* soleil2019", "*Mot de passe :* [password removed]"),
        ("**Password**: Tr0ub4dor&3", "**Password**: [password removed]"),
        ("*Password:* *hunter22*", "*Password:* [password removed]"),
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


def test_found_secret_is_removed_everywhere_including_links():
    body = (
        "Защитный код - 4FD2A91C\n"
        "Изменить: http://example.ru/queue/chng.aspx?id=51247&cd=4FD2A91C"
    )
    text = redacted_body(body)[0]
    assert "4FD2A91C" not in text


def test_code_found_in_subject_is_removed_from_body_where_it_is_glued_to_text():
    analysis = analyse("394826 — это ваш код Facebook", "Введите этот код:394826Никому не", True)
    body = redact("Введите этот код:394826Никому не", analysis.body)
    assert "394826" not in body


def test_lookalike_letters_do_not_hide_password_label():
    assert redacted_body("Парoль: XbTRm")[0] == "Парoль: [password removed]"


def test_label_repeated_before_the_password_does_not_hide_it():
    body = "используя следующий пароль:\n\nПарoль: XbTRm\n\nПрежде"
    assert "XbTRm" not in redacted_body(body)[0]


def test_password_in_guillemets():
    body = "пароль: « qWe-RTk-ui4-oPa»"
    assert redacted_body(body)[0] == "пароль: « [password removed]»"


@pytest.mark.parametrize(
    "body, expected",
    [
        ("*Code de connexion :* 482913", "*Code de connexion :* [code removed]"),
        ("*API key:* abcdefghijklmnop1234", "*API key:* [secret removed]"),
    ],
)
def test_bold_labels_do_not_hide_the_value(body, expected):
    assert redacted_body(body)[0] == expected


def test_a_bullet_after_the_word_code_is_not_a_code():
    body = "Notes on clean code\n\n* SHIP SMALL CHANGES\n\nWe are SHIPPING daily"
    assert redacted_body(body)[0] == body


def test_lowercase_labelled_code_with_digits():
    body = "Индивидуальный код участника: k27-3-48120"
    assert redacted_body(body)[0] == "Индивидуальный код участника: [code removed]"


def test_mixed_case_cyrillic_door_code():
    body = "подъезд 2, код подъезда - м41р3385, Иван"
    assert redacted_body(body)[0] == "подъезд 2, код подъезда - [code removed], Иван"


@pytest.mark.parametrize(
    "body",
    [
        "Your recovery code is 482913. Or use this code in the app.",
        "Ваш код восстановления: 482913",
    ],
)
def test_single_recovery_code_is_a_one_time_code(body):
    analysis = analyse("Instagram", body, True)
    assert analysis.decision == "REDACT"
    assert "482913" not in redact(body, analysis.body)


def test_recovery_code_passed_on_by_a_person_is_withheld():
    body = "login ivanov\npassword Xy7pq\nкод восстановления  88213"
    assert analyse("Кошелёк", body, False).quarantine == ["recovery code"]


@pytest.mark.parametrize(
    "body",
    [
        "Your order 48291375 is ready. Pickup code: 7731",
        "Votre colis est disponible. Code de retrait : 552190",
        "Ваш заказ 48291375 доставлен в пункт выдачи. Код получения: 7731",
    ],
)
def test_order_and_parcel_codes_are_kept(body):
    assert analyse("Your parcel", body, True).decision == "SAFE"


def test_appointment_security_code_and_its_manage_links_are_kept():
    body = (
        "Номер заявки - 51247\nЗащитный код - 4FD2A91C\n"
        "Изменить: http://example.ru/queue/chng.aspx?ac=chng&id=51247&cd=4FD2A91C"
    )
    assert analyse("Запись на прием", body, False).body == []


def test_commerce_words_do_not_shield_a_verification_code():
    body = "Your order is on hold. Verification code: 482913"
    assert "482913" not in redacted_body(body)[0]


ORDER_LINK = "https://shop.example/56879153315/orders/9f8e7d6c5b4a39281706/authenticate?key=0a1b2c3d4e5f60718293"


@pytest.mark.parametrize(
    "subject, body",
    [
        ("Commande QW58314 confirmée", f"Voir votre commande : {ORDER_LINK}"),
        ("Votre colis", "Suivre : https://www.laposte.fr/outils/suivre-vos-envois?code=6A12345678901"),
        ("Newsletter", f"Your recent purchase: {ORDER_LINK}"),
    ],
)
def test_order_and_tracking_links_are_kept(subject, body):
    assert analyse(subject, body, True).body == []


@pytest.mark.parametrize(
    "subject, body",
    [
        (
            "Your order has shipped",
            "Set up your account: https://shop.example/account/activate/7f6e5d4c3b2a19087f6e?token=9a8b7c6d5e4f",
        ),
        (
            "Your order has shipped",
            "Sign in to track it: https://click.example/ls/c/7f6e5d4c3b2a19087f6e5d4c3b2a",
        ),
        ("Your order: verify your email", f"Verify: {ORDER_LINK}"),
        (
            "Welcome",
            "Confirm your email: https://click.example/track/7f6e5d4c3b2a19087f6e5d4c3b2a",
        ),
    ],
)
def test_account_access_links_in_order_emails_are_removed(subject, body):
    assert redact(body, analyse(subject, body, True).body).count("[link removed") == 1


def test_unparseable_link_is_removed():
    assert redacted_body("see http://[broken/path")[0] == "see [link removed]"


def test_findings_covering_the_same_text_produce_one_redaction():
    body = "password: https://x.example.com/reset?token=abc123def456ghi789"
    assert redacted_body(body)[0] == "password: [password removed]"
