from email_gateway.confusables import fold


def test_latin_lookalike_in_cyrillic_word_becomes_cyrillic():
    assert fold("Парoль: XbTRm") == "Пароль: XbTRm"


def test_cyrillic_lookalikes_in_latin_word_become_latin():
    assert fold("Y\u043eur verific\u0430tion c\u043ede") == "Your verification code"


def test_single_script_words_and_codes_are_unchanged():
    text = "код подъезда - м41р3385, password: Tr0ub4dor"
    assert fold(text) == text


def test_folding_preserves_length():
    text = "Парoль и Yоur cоde"
    assert len(fold(text)) == len(text)
