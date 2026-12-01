"""Cheap language guess for uz / ru / en (documents.detected_language, EC-B-06).

A heuristic, not a model: script ratio for Russian, a handful of very common
Uzbek Latin markers for Uzbek. It only has to warn a recruiter that a CV is
in a language the interview does not run in.
"""

from __future__ import annotations

import re

from app.domain.text.normalize import fold

_UZ_MARKERS = re.compile(r"\b(?:va|bilan|uchun|bo'lib|qilish|ishlagan|tajriba|o'z|g'|yil|hamda)\b")


def guess_language(text: str) -> str | None:
    sample = text[:5000]
    letters = [c for c in sample if c.isalpha()]
    if len(letters) < 20:
        return None
    cyrillic = sum(1 for c in letters if "Ѐ" <= c <= "ӿ") / len(letters)
    if cyrillic > 0.4:
        return "ru"
    folded = fold(sample)
    words = max(1, len(folded.split()))
    if len(_UZ_MARKERS.findall(folded)) / words > 0.03 or "o'" in folded or "g'" in folded:
        return "uz"
    return "en"


# Short-text cues for the assistant's reply language. `guess_language` needs
# 20 letters; a recruiter's "привет" or "Kim yaxshi?" has fewer.
_UZ_CYRILLIC = set("ўқғҳ")
_UZ_WORDS = frozenset({
    "salom", "assalomu", "rahmat", "kim", "qaysi", "nima", "nimaga", "qanday", "qancha",
    "haqida", "nomzod", "nomzodlar", "bilan", "uchun", "qilgan", "ishlagan", "bormi",
    "yaxshi", "kerak", "ayting", "menga"
})  # fmt: skip
_EN_WORDS = frozenset({
    "hi", "hello", "hey", "thanks", "thank", "who", "what", "which", "how", "why", "where",
    "when", "is", "are", "was", "were", "did", "does", "the", "a", "an", "about", "tell",
    "me", "show", "list", "best", "candidates", "candidate"
})  # fmt: skip


def reply_language(text: str, fallback: str) -> str:
    """uz / ru / en for a reply to `text`; `fallback` (the UI locale) when unsure."""
    letters = [c for c in text.casefold() if c.isalpha()]
    if not letters:
        return fallback
    cyrillic = [c for c in letters if "\u0400" <= c <= "\u04ff"]
    if len(cyrillic) / len(letters) > 0.5:
        return "uz" if _UZ_CYRILLIC & set(cyrillic) else "ru"
    folded = fold(text)
    words = set(re.findall(r"[a-z']+", folded))
    if words & _UZ_WORDS or "o'" in folded or "g'" in folded:
        return "uz"
    if words & _EN_WORDS:
        return "en"
    return fallback
