"""LLM text so far -> the next complete sentence for TTS.

The gateway's TTS returns whole files (ADR-0012), so the reply is synthesized
one sentence at a time and the first sentence starts while the model is
still writing. Where the cut falls decides TTFA (NFR-01): too early and an
abbreviation or a decimal splits a sentence in two with a pause in the middle;
too late and the candidate waits.

Rules: end at . ! ? … followed by whitespace, except after a known
abbreviation, a single initial, or inside a number ("3.5"); never emit
fragments shorter than `min_chars` (they are merged into the next one);
force a cut at a comma past `max_chars` so a reply that never ends a
sentence still gets spoken.
"""

from __future__ import annotations

import re

_ABBREVIATIONS = {
    "e.g", "i.e", "etc", "vs", "mr", "mrs", "ms", "dr", "prof", "inc", "ltd", "jr", "sr", "no", "approx",
    "т.е", "т.д", "т.п", "г", "гг", "др", "им", "напр", "см", "стр", "т.к",
}  # fmt: skip
_END = re.compile(r"[.!?…]+[\"')\]»]*(?=\s)")


class SentenceSplitter:
    def __init__(self, *, min_chars: int = 12, max_chars: int = 220) -> None:
        self._buffer = ""
        self.min_chars = min_chars
        self.max_chars = max_chars

    def feed(self, text: str) -> list[str]:
        self._buffer += text
        out: list[str] = []
        while True:
            cut = self._find_cut()
            if cut is None:
                break
            sentence, self._buffer = self._buffer[:cut].strip(), self._buffer[cut:].lstrip()
            if sentence:
                out.append(sentence)
        return out

    def flush(self) -> list[str]:
        rest, self._buffer = self._buffer.strip(), ""
        return [rest] if rest else []

    def _find_cut(self) -> int | None:
        for match in _END.finditer(self._buffer):
            end = match.end()
            if end < self.min_chars:
                continue
            before = self._buffer[: match.start()]
            word = before.rsplit(maxsplit=1)[-1].lower() if before.strip() else ""
            if match.group().startswith(".") and (
                word.rstrip(".") in _ABBREVIATIONS or len(word) == 1
            ):
                continue
            if (
                match.group().startswith(".")
                and re.search(r"\d$", before)
                and re.match(r"\s*\d", self._buffer[end:])
            ):
                continue
            return end
        if len(self._buffer) > self.max_chars:
            comma = self._buffer.rfind(", ", self.min_chars, self.max_chars)
            return comma + 1 if comma != -1 else self.max_chars
        return None
