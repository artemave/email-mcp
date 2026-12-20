import json

from email_gateway.classifier import chunks, resolve, with_link_placeholders
from email_gateway.rules import Span


def answer(secrets=(), links=(), withhold=False) -> str:
    return json.dumps({"secrets": list(secrets), "links": list(links), "withhold": withhold})


def test_links_are_numbered_and_long_values_shortened():
    text = "Reset: https://example.com/reset/a8F3kQ9zLm2xVb7T?u=42 or see https://example.com/help"
    shown, links = with_link_placeholders(text)
    assert shown == "Reset: [link 1: example.com/reset/…?u=42] or see [link 2: example.com/help]"
    assert [text[s:e] for s, e in links] == [
        "https://example.com/reset/a8F3kQ9zLm2xVb7T?u=42",
        "https://example.com/help",
    ]


def test_flagged_secret_is_removed_everywhere():
    body = "it's hunter22 now, again: hunter22"
    review = resolve(answer(["hunter22"]), "Wifi", body, [])
    assert [body[s.start : s.end] for s in review.body] == ["hunter22", "hunter22"]
    assert review.quarantine == []


def test_secret_is_located_despite_case_and_whitespace_differences():
    body = "code: four  seven\ntwo one"
    review = resolve(answer(["Four seven two one"]), "", body, [])
    assert review.body == [Span(6, 25, "[removed]")]


def test_flagged_link_is_removed_by_number():
    body = "a https://x.example/1 b https://y.example/2"
    links = [(2, 21), (24, 43)]
    review = resolve(answer(links=[2, 7]), "", body, links)
    assert review.body == [Span(24, 43, "[link removed: y.example]")]


def test_text_that_cannot_be_located_withholds_the_email():
    review = resolve(answer(["hunter22"]), "Hi", "no secret here", [])
    assert review.quarantine == ["classifier flagged text it could not locate"]


def test_placeholders_and_short_strings_are_ignored():
    review = resolve(answer(["[code removed]", "[link 1: x]", "ab"]), "Hi", "[code removed] ab", [])
    assert (review.subject, review.body, review.quarantine) == ([], [], [])


def test_unreadable_or_truncated_answer_withholds_the_email():
    assert resolve("", "Hi", "body", []).quarantine == ["classifier answer unreadable"]
    assert resolve('{"secrets": [', "Hi", "body", []).quarantine == ["classifier answer unreadable"]


def test_withhold_answer_withholds_the_email():
    assert resolve(answer(withhold=True), "Hi", "body", []).quarantine == [
        "classifier withheld the email"
    ]


def test_long_body_is_split_at_line_ends_with_offsets():
    body = "".join(f"line {i}\n" for i in range(3000))
    pieces = list(chunks(body, count_tokens=lambda t: len(t) // 2))
    assert len(pieces) > 1
    assert "".join(p for _, p in pieces) == body
    assert all(body[offset : offset + len(p)] == p for offset, p in pieces)
    assert all(p.endswith("\n") for _, p in pieces)


def test_a_list_of_secrets_withholds_the_email():
    body = "8f3k-2l9d 7h2j-1k4m 9q8w-3e4r 5t6y-7u8i"
    review = resolve(answer(body.split()), "Keep these safe", body, [])
    assert review.quarantine == ["classifier found a list of secrets"]


def test_repeats_of_one_secret_are_not_a_list():
    body = "hunter22 hunter22 hunter22 hunter22"
    assert resolve(answer(["hunter22"] * 4), "Hi", body, []).quarantine == []


def test_a_phrase_length_secret_withholds_the_email():
    phrase = "orbit lunar cactus shield pepper velvet harbor quiz ember mango tunnel rhythm"
    review = resolve(answer([phrase]), "Your wallet", f"Words: {phrase}", [])
    assert review.quarantine == ["classifier found a secret phrase"]


def test_a_spelled_out_code_is_not_a_phrase():
    body = "code: four seven two one nine three"
    assert resolve(answer(["four seven two one nine three"]), "", body, []).quarantine == []
