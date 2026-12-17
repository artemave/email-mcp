import pytest

from email_gateway.urls import mentions_account_access, mentions_order


@pytest.mark.parametrize(
    "url",
    [
        "https://shop.example/account/login?redirect=/orders/1",
        "https://shop.example/autologin/a57e4f",
        "https://id.example/sso/start?t=1",
        "https://id.example/x?step=2fa",
    ],
)
def test_account_access_urls(url):
    assert mentions_account_access(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://shop.example/c/kitchen_accessories?c=1",
        "https://shop.example/r/aYh9yy_OTPigniwx",
        "https://shop.example/r/kltxtG2FAasyau",
    ],
)
def test_lookalike_substrings_are_not_account_access(url):
    assert not mentions_account_access(url)


def test_order_words_are_read_from_the_path_only():
    assert mentions_order("https://shop.example/fr/orders/search?checksum=abc")
    assert not mentions_order("https://shop.example/r/abc?utm_campaign=order")
