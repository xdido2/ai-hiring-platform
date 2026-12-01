"""Scripted STT: returns queued texts, one per uploaded chunk.

Audio cannot be "understood" offline, so tests script what each chunk says
and the fake spreads the words evenly over the chunk's real duration. That
keeps the timing arithmetic (offsets, evidence start_ms) honest.
"""

from __future__ import annotations

import io
import math
import wave
from collections import deque

from app.adapters.gateway.limiter import Priority
from app.adapters.stt.base import Transcript, Word


def wav_duration_ms(wav: bytes) -> int:
    with wave.open(io.BytesIO(wav)) as reader:
        return int(reader.getnframes() * 1000 / reader.getframerate())


class FakeSTT:
    def __init__(
        self, default_text: str = "I have worked with Python and PostgreSQL for five years."
    ) -> None:
        self.queue: deque[str | Exception] = deque()
        self.default_text = default_text
        self.calls: list[dict[str, object]] = []

    def script(self, *texts: str | Exception) -> None:
        self.queue.extend(texts)

    async def transcribe(
        self,
        wav: bytes,
        *,
        language: str,
        prompt: str | None,
        priority: Priority,
    ) -> Transcript:
        duration = wav_duration_ms(wav)
        self.calls.append({"duration_ms": duration, "language": language, "prompt": prompt})
        item = self.queue.popleft() if self.queue else self.default_text
        if isinstance(item, Exception):
            raise item
        parts = item.split()
        step = duration / max(1, len(parts))
        words = [
            Word(text=part, start_ms=int(i * step), end_ms=int((i + 1) * step), probability=0.95)
            for i, part in enumerate(parts)
        ]
        return Transcript(
            text=item,
            words=words,
            billed_seconds=math.ceil(duration / 1000),
            model_label="fake:stt",
        )
