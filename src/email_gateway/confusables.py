import re

LATIN_TO_CYRILLIC = str.maketrans(
    "aceopxyABCEHKMOPTXYk",
    "асеорхуАВСЕНКМОРТХУк",
)
CYRILLIC_TO_LATIN = str.maketrans(
    "асеорхуАВСЕНКМОРТХУк",
    "aceopxyABCEHKMOPTXYk",
)
WORD = re.compile(r"[^\W\d_]+")
CYRILLIC = re.compile(r"[\u0400-\u04FF]")


def fold(text: str) -> str:
    """Rewrites each mixed-script word in its majority script, one character for one.

    Offsets are preserved, so matches found in the folded text apply to the original.
    """
    return WORD.sub(_fold_word, text)


def _fold_word(match: re.Match) -> str:
    word = match.group()
    cyrillic = len(CYRILLIC.findall(word))
    if cyrillic in (0, len(word)):
        return word
    if cyrillic * 2 >= len(word):
        return word.translate(LATIN_TO_CYRILLIC)
    return word.translate(CYRILLIC_TO_LATIN)
