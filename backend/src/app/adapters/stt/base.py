"""STT contract: one pause-bounded chunk in, words with timings out.

The gateway takes whole files only (ADR-0012), so this is deliberately not a
streaming interface: `services/voice_pipeline.py` decides which chunk to send
and when. Timings in the result are relative to the chunk start; the pipeline
offsets them to milliseconds from session start.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.adapters.gateway.limiter import Priority


@dataclass(frozen=True)
class Word:
    text: str
    start_ms: int
    end_ms: int
    probability: float


@dataclass(frozen=True)
class Transcript:
    text: str
    words: list[Word]
    billed_seconds: int  # usage.seconds: rounded up per chunk, the figure NFR-19 counts
    model_label: str  # "provider:configured-id", since the response echoes no model


class STT(Protocol):
    async def transcribe(
        self,
        wav: bytes,
        *,
        language: str,
        prompt: str | None,
        priority: Priority,
    ) -> Transcript: ...
