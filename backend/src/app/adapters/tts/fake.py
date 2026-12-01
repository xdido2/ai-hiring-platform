"""Deterministic TTS: a quiet tone whose length follows the text (~55 ms/char)."""

from __future__ import annotations

import asyncio

import numpy as np

from app.adapters.gateway.limiter import Priority
from app.adapters.tts.base import Speech


class FakeTTS:
    def __init__(
        self, ms_per_char: float = 55.0, fail_times: int = 0, delay_sec: float = 0.0
    ) -> None:
        self.ms_per_char = ms_per_char
        self.fail_times = fail_times
        self.delay_sec = delay_sec  # synthesis time, for tests that race it
        self.calls: list[str] = []

    async def synthesize(
        self,
        text: str,
        *,
        voice: str,
        language: str,
        priority: Priority,
    ) -> Speech:
        self.calls.append(text)
        if self.delay_sec:
            await asyncio.sleep(self.delay_sec)
        if self.fail_times > 0:
            self.fail_times -= 1
            raise RuntimeError("fake tts failure")
        samples = int(16_000 * min(8.0, max(0.3, len(text) * self.ms_per_char / 1000)))
        t = np.arange(samples) / 16_000
        tone = (0.05 * np.sin(2 * np.pi * 220 * t) * 32767).astype("<i2")
        return Speech(pcm16=tone.tobytes(), sample_rate=16_000, characters=len(text))
