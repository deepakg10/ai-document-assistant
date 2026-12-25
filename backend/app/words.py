"""Splits text into sentences and word stems, so "refunds" also finds "refunded"."""

import re

_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)?")
_SENTENCE = re.compile(r"(?<=[.!?])[\"')\]]*\s+(?=[\"'(\[]?[A-Z0-9])|\n\s*\n|\n(?=\s*[-•*]\s)")
# A short line without a full stop, followed by a new line with a capital letter, is a heading.
_HEADING = re.compile(r"^([^\n]{1,60}[^\s.!?,;:])\n(?=[A-Z])", re.M)

STOP_WORDS = frozenset(
    "a about all am an and any are as at be been being but by can could did do does doing for "
    "from get gets had has have he her his how i if in into is it its long many me much my of on "
    "or our please she should so some tell than that the their them there these they this those "
    "to us was we were what when where which who whom whose why will with would you your".split()
)


def stem(word: str) -> str:
    """A small English stemmer. It only has to treat a word the same way every time."""
    word = word.lower().replace("’", "'").removesuffix("'s")
    if len(word) <= 3 or not word.isascii() or not word.isalpha():
        return word
    for ending, replacement in (
        ("ies", "y"), ("sses", "ss"), ("ing", ""), ("ed", ""), ("es", ""), ("s", ""), ("ly", ""),
    ):  # fmt: skip
        if word.endswith(ending) and not word.endswith("ss"):
            base = word[: -len(ending)] + replacement
            if len(base) >= 3 and re.search("[aeiouy]", base):
                word = base
                break
    if len(word) > 3 and word[-1] == word[-2] and word[-1] not in "aeiouls":
        word = word[:-1]  # planned -> plann -> plan
    return word.removesuffix("e") if len(word) > 3 else word


def stems(text: str) -> list[str]:
    return [stem(w) for w in _WORD.findall(text)]


def question_terms(question: str) -> list[str]:
    """The meaningful words of a question, each one once."""
    words = [w for w in _WORD.findall(question) if w.lower() not in STOP_WORDS]
    return list(dict.fromkeys(stem(w) for w in words))[:30]


def sentences(text: str) -> list[str]:
    return [
        " ".join(s.split())
        for s in _SENTENCE.split(_HEADING.sub(r"\1\n\n", text))
        if s and s.strip()
    ]


def mark_matches(text: str, terms: set[str]) -> list[dict]:
    """Splits text into pieces that say whether they match, so the page never needs HTML."""
    pieces: list[dict] = []
    position = 0
    for match in _WORD.finditer(text):
        if stem(match.group()) in terms:
            if match.start() > position:
                pieces.append({"text": text[position : match.start()], "match": False})
            pieces.append({"text": match.group(), "match": True})
            position = match.end()
    if position < len(text):
        pieces.append({"text": text[position:], "match": False})
    return pieces
