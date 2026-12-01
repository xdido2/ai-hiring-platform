"""TTS contract: one sentence in, 16 kHz mono PCM16 out.

The gateway returns whole files (ADR-0012), so the unit of synthesis is a
sentence: the first one is synthesized while the LLM is still writing the rest.
The adapter resamples at its own edge so everything behind it sees one format.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.adapters.gateway.limiter import Priority


@dataclass(frozen=True)
class Speech:
    pcm16: bytes  # 16 kHz mono little-endian
    sample_rate: int
    characters: int  # the gateway reports no TTS usage; this is the billing unit (NFR-19)

    @property
    def duration_ms(self) -> int:
        return int(len(self.pcm16) / 2 * 1000 / self.sample_rate)


class TTS(Protocol):
    async def synthesize(
        self,
        text: str,
        *,
        voice: str,
        language: str,
        priority: Priority,
    ) -> Speech: ...
