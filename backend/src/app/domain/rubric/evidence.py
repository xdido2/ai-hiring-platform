"""Quote verification: a claimed quote is re-located in the stored source (FR-E-06).

The grader returns quotes; this module decides whether each one is real.
- verified_exact: the folded quote is a substring of the folded source;
- verified_fuzzy: a near-identical span exists (rapidfuzz partial ratio at
  or above the threshold), which absorbs STT punctuation and the model
  dropping a filler word;
- unverified: nothing close enough. An unverified quote is a hallucinated
  one: it can only support `not_assessed`, and it forces needs_review.

Then, for transcript quotes, the character span is mapped onto the STT word
timings so the evidence carries start_ms/end_ms that seek the recording to
the sentence, not just the turn (FR-G-03).

Pure computation (rapidfuzz is an algorithm library, no I/O).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from rapidfuzz import fuzz

from app.domain.text.normalize import match_form

Status = Literal["verified_exact", "verified_fuzzy", "unverified"]
MIN_QUOTE_CHARS = 8


@dataclass(frozen=True)
class QuoteMatch:
    status: Status
    offset: int | None  # character offset in the ORIGINAL source text
    length: int | None
    score: float | None  # 0-1


def _clean(quote: str) -> str:
    return quote.strip().strip("\"'«»“”„").rstrip(".…").strip()


_ELLIPSIS = re.compile(r"\s*(?:\.{3}|…)\s*")


def locate(quote: str, source: str, *, fuzzy_threshold: float = 90.0) -> QuoteMatch:
    """Find `quote` in `source`. A quote the model stitched from several spans
    with "..." is verified fragment by fragment, in order (seen live: the
    model elides the middle of a long answer). Each fragment must be real;
    the whole counts as fuzzy at best, because the joined text never existed."""
    fragments = [f for f in _ELLIPSIS.split(_clean(quote)) if f.strip()]
    if len(fragments) > 1:
        return _locate_fragments(fragments, source, fuzzy_threshold)
    return _locate_one(quote, source, fuzzy_threshold)


def _locate_fragments(fragments: list[str], source: str, threshold: float) -> QuoteMatch:
    matches: list[QuoteMatch] = []
    cursor = 0
    for fragment in fragments:
        match = _locate_one(fragment, source[cursor:], threshold)
        if match.offset is None or match.length is None:
            return QuoteMatch("unverified", None, None, None)
        matches.append(QuoteMatch(match.status, cursor + match.offset, match.length, match.score))
        cursor += match.offset + match.length
    first, last = matches[0], matches[-1]
    assert first.offset is not None and last.offset is not None and last.length is not None
    score = min(m.score or 0 for m in matches)
    return QuoteMatch(
        "verified_fuzzy", first.offset, last.offset + last.length - first.offset, round(score, 4)
    )


def _locate_one(quote: str, source: str, fuzzy_threshold: float) -> QuoteMatch:
    needle, _ = match_form(_clean(quote))
    haystack, index = match_form(source)
    if len(needle) < MIN_QUOTE_CHARS or not haystack:
        return QuoteMatch("unverified", None, None, None)
    found = haystack.find(needle)
    if found != -1:
        start = index[found]
        end = index[found + len(needle) - 1] + 1
        return QuoteMatch("verified_exact", start, end - start, 1.0)
    best = _best_window(needle, haystack)
    if best is None or best[0] < fuzzy_threshold:
        return QuoteMatch("unverified", None, None, None)
    score, window_start, window_end = best
    start = index[window_start]
    end = index[window_end - 1] + 1
    return QuoteMatch("verified_fuzzy", start, end - start, round(score / 100, 4))


def _best_window(needle: str, haystack: str) -> tuple[float, int, int] | None:
    """Best-matching span of the haystack, on word boundaries, within ±25% of
    the quote's length. A fixed-width window (partial_ratio) punishes a
    dropped filler word; this does not. Transcripts are short, so the
    quadratic scan is cheap."""
    starts = [0] + [i + 1 for i, c in enumerate(haystack) if c == " "]
    ends = [i for i, c in enumerate(haystack) if c == " "] + [len(haystack)]
    low, high = int(len(needle) * 0.75), int(len(needle) * 1.25) + 1
    best: tuple[float, int, int] | None = None
    for start in starts:
        for end in ends:
            if end <= start or end - start < low:
                continue
            if end - start > high:
                break
            score = fuzz.ratio(needle, haystack[start:end])
            if best is None or score > best[0]:
                best = (score, start, end)
    return best


def span_ms(
    quote: str,
    words: list[dict[str, Any]] | None,
    *,
    fallback: tuple[int, int],
    fuzzy_threshold: float = 90.0,
) -> tuple[int, int]:
    """Milliseconds from session start for the words the quote covers."""
    if not words:
        return fallback
    joined = ""
    starts: list[int] = []
    for word in words:
        if joined:
            joined += " "
        starts.append(len(joined))
        joined += str(word["w"])
    match = locate(quote, joined, fuzzy_threshold=fuzzy_threshold)
    if match.offset is None or match.length is None:
        return fallback
    first = max(i for i, s in enumerate(starts) if s <= match.offset)
    last_char = match.offset + match.length - 1
    last = max(i for i, s in enumerate(starts) if s <= last_char)
    return int(words[first]["s"]), int(words[last]["e"])
