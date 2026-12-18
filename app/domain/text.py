"""Text normalization for product search: accents, case and punctuation do not matter."""

import re
import unicodedata

_NON_ALNUM = re.compile(r"[^a-z0-9]+")

# Words of a question that never identify a product.
STOP_WORDS = frozenset(
    "le la les de des du un une et en au aux pour sur avec dans par quel quelle quels quelles "
    "est ce cette ces mon ma mes combien prix tva il elle on je qui que quoi".split()
)


def normalize(text: str | None) -> str:
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text)
    without_accents = "".join(char for char in decomposed if not unicodedata.combining(char))
    return _NON_ALNUM.sub(" ", without_accents.lower()).strip()


def search_words(query: str | None) -> list[str]:
    """Distinct meaningful words of a query, in order."""
    words: list[str] = []
    for word in normalize(query).split():
        if len(word) < 2 or word in STOP_WORDS or word in words:
            continue
        words.append(word)
    return words
