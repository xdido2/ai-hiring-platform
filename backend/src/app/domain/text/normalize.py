"""One normal form for text that is matched or searched.

Quote verification (FR-E-06) and the keyword half of hybrid search must fold
the same variants identically, or a quote that matches in one place misses in
the other. Uzbek Latin writes the modifier letters ʻ (U+02BB, in oʻ / gʻ) and
ʼ (U+02BC, the tutuq belgisi); keyboards and the STT produce ', ‘, ’ or a
backtick instead (ADR-0012: the STT turns ʻ into ASCII ' and can split
"Oʻzingiz" into "O" + "'zingiz"). FAIR-09: a candidate must not lose a
verified quote to an apostrophe.

Pure functions, no I/O (code-layout.md rule 1).
"""

from __future__ import annotations

import re
import unicodedata

APOSTROPHES = "ʻʼ‘’`´ʹ′"
_APOSTROPHE_TABLE = str.maketrans(dict.fromkeys(APOSTROPHES, "'"))
# The STT split: a lone letter followed by "'word" is rejoined ("o 'zingiz" -> "o'zingiz").
_SPLIT_APOSTROPHE = re.compile(r"\b([og])\s+'(?=\w)", re.IGNORECASE)
_SPACES = re.compile(r"\s+")
_TOKEN = re.compile(r"[\w']+", re.UNICODE)


def fold_apostrophes(text: str) -> str:
    return _SPLIT_APOSTROPHE.sub(r"\1'", text.translate(_APOSTROPHE_TABLE))


def fold(text: str) -> str:
    """Case-folded, NFC, apostrophes unified, whitespace collapsed."""
    text = unicodedata.normalize("NFC", text)
    text = fold_apostrophes(text).casefold()
    return _SPACES.sub(" ", text).strip()


def tokens(text: str) -> list[str]:
    return [token.strip("'") for token in _TOKEN.findall(fold(text)) if token.strip("'")]


def for_search(text: str) -> str:
    """What is stored in `document_chunks.content` and fed to to_tsvector.

    Only apostrophes are folded here (case and spacing are the search
    engine's business). It has to happen in Python before the insert, because
    a GENERATED tsvector column cannot call this function.
    """
    return fold_apostrophes(unicodedata.normalize("NFC", text))


def match_form(text: str) -> tuple[str, list[int]]:
    """The normal form used for quote matching, plus a map from each output
    character back to its index in `text`.

    Same folding as `fold()` (NFC, apostrophes, case, whitespace, the STT
    split), done character by character so a match found in the folded text
    can be highlighted in the original (`evidence.match_offset`).
    Both the quote and the source go through this one function, so they are
    folded identically by construction (FAIR-09).
    """
    source = unicodedata.normalize("NFC", text).translate(_APOSTROPHE_TABLE)
    out: list[str] = []
    index: list[int] = []
    pending_space: int | None = None
    for position, char in enumerate(source):
        if char.isspace():
            if out and pending_space is None:
                pending_space = position
            continue
        if pending_space is not None:
            # "o 'zingiz" -> "o'zingiz": drop a space before an apostrophe that
            # follows a lone o/g, the split the STT produces.
            lone = len(out) >= 1 and out[-1] in "og" and (len(out) == 1 or out[-2] == " ")
            if not (char == "'" and lone):
                out.append(" ")
                index.append(pending_space)
            pending_space = None
        for folded in char.casefold():
            out.append(folded)
            index.append(position)
    return "".join(out), index
