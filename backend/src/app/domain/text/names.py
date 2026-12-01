"""Finding a candidate's name in a recruiter's question (assistant, FR-G-05).

Names are stored the way the candidate typed them, often in Latin
("Abdurashid Demo"). Recruiters ask in Russian or Uzbek, in either script,
and inflect the name: "Абдурашида", "Абдурашиду", "Abdurashidni",
"Abdurashidning". Neither full-text search nor embeddings connect those
forms to the stored one, so the assistant used to answer "no source" about a
candidate who was right there.

Both sides are reduced to one Latin skeleton (Cyrillic transliterated,
apostrophes dropped, kh -> x), then a name token matches a question token if:
- it is equal, possibly followed by a case ending from a closed list, or
- (names of 5+ letters) the stem is close by edit ratio, which covers
  transliteration variants: Muhammad / Мухаммад -> muxammad, Valiyev / Валиев.

Pure functions, no I/O (code-layout.md rule 1).
"""

from __future__ import annotations

import re

from rapidfuzz import fuzz

from app.domain.text.normalize import fold

# Russian and Uzbek Cyrillic -> Uzbek Latin, which is also what most Uzbek
# names are typed in. "дж" first: Джамшид is Jamshid, not Dzhamshid.
_DIGRAPHS = (("дж", "j"),)
_CYRILLIC = str.maketrans(
    {
        "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo",
        "ж": "j", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
        "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
        "ф": "f", "х": "x", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "",
        "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya",
        "ў": "o", "қ": "q", "ғ": "g", "ҳ": "h",
    }
)  # fmt: skip
_WORD = re.compile(r"[a-z]+")

# Case endings after transliteration. Russian: Абдурашид-а/-у/-ом/-е,
# Хикматов-а (also the feminine surname). Uzbek: -ni, -ning, -ga/-ka/-qa,
# -dan, -da. A closed list, not "any short tail": Ali + "sher" is Alisher,
# a different person.
ENDINGS = ("", "a", "u", "om", "em", "e", "oy", "ey", "im", "ya", "yu", "i",
           "ni", "ning", "niki", "ga", "ka", "qa", "dan", "da", "day", "dek")  # fmt: skip
MIN_NAME_TOKEN = 3
FUZZY_MIN = 85.0
FUZZY_MIN_LENGTH = 5  # shorter names match exactly (plus an ending) or not at all


def skeleton_tokens(text: str) -> list[str]:
    """Latin skeleton words: 'Хикматов' and 'Khikmatov' both give 'xikmatov'."""
    folded = fold(text).replace("'", "")
    for cyrillic, latin in _DIGRAPHS:
        folded = folded.replace(cyrillic, latin)
    latin = folded.translate(_CYRILLIC).replace("kh", "x")
    return _WORD.findall(latin)


def _token_matches(name: str, word: str) -> bool:
    for ending in ENDINGS:
        if ending and not word.endswith(ending):
            continue
        stem = word[: len(word) - len(ending)] if ending else word
        if stem == name:
            return True
        close_length = len(name) >= FUZZY_MIN_LENGTH and abs(len(stem) - len(name)) <= 2
        if close_length and fuzz.ratio(name, stem) >= FUZZY_MIN:
            return True
    return False


def _matched_words(question_words: list[str], full_name: str) -> frozenset[int]:
    """Indices of the question words that name one of this person's name parts."""
    parts = [p for p in skeleton_tokens(full_name) if len(p) >= MIN_NAME_TOKEN]
    return frozenset(
        i for i, word in enumerate(question_words) if any(_token_matches(p, word) for p in parts)
    )


def mentioned_names(question: str, names: dict[str, str], *, limit: int = 3) -> list[str]:
    """Keys of `names` (id -> full name) the question mentions, best match first.

    A person is dropped when another one matched a strict superset of the
    same question words: "Али Валиев" means that Ali, not every Ali, while
    "Сравни Али Каримова и Джамшида" keeps both people it names.
    """
    words = skeleton_tokens(question)
    if not words:
        return []
    matched = {key: _matched_words(words, name) for key, name in names.items()}
    matched = {key: hit for key, hit in matched.items() if hit}
    kept = [
        key
        for key, hit in matched.items()
        if not any(other > hit for other_key, other in matched.items() if other_key != key)
    ]
    kept.sort(key=lambda key: -len(matched[key]))
    return kept[:limit]


def mentions_any(text: str, names: list[str]) -> bool:
    words = skeleton_tokens(text)
    return any(_matched_words(words, name) for name in names)
