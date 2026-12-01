"""VAD contract: the one model in the system, and it stays local (stack.md §6).

Two jobs no provider can do for us: cancel playback within 300 ms of
barge-in without a network round trip (NFR-02), and decide where STT chunks
close while the candidate is still talking (ADR-0012).

The model only answers "how likely is this 32 ms window speech". Turning that
into frames and decisions is `VadStream` (here) and `domain/interview/chunking.py`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np

WINDOW_SAMPLES = 512  # 32 ms at 16 kHz: Silero v5's fixed window
WINDOW_MS = 32


class VadModel(Protocol):
    def reset(self) -> None: ...

    def speech_probability(self, window: np.ndarray) -> float:
        """`window` is float32 in [-1, 1], exactly WINDOW_SAMPLES long."""
        ...


@dataclass(frozen=True)
class VadFrame:
    start_ms: int  # offset of this window inside the stream
    is_speech: bool
    probability: float


class VadStream:
    """Per-connection buffer: arbitrary PCM16 frames in, 32 ms decisions out.

    Hysteresis (enter at `threshold`, leave at `threshold - 0.15`) is the
    usual Silero practice: it stops a single quiet syllable from flipping the
    state and closing a chunk mid-word.
    """

    def __init__(self, model: VadModel, *, threshold: float = 0.5) -> None:
        self._model = model
        self._threshold = threshold
        self._buffer = np.zeros(0, dtype=np.float32)
        self._position_ms = 0
        self._speaking = False

    def reset(self) -> None:
        self._model.reset()
        self._buffer = np.zeros(0, dtype=np.float32)
        self._speaking = False

    def feed(self, pcm16: bytes) -> list[VadFrame]:
        samples = np.frombuffer(pcm16, dtype="<i2").astype(np.float32) / 32768.0
        self._buffer = np.concatenate([self._buffer, samples])
        frames: list[VadFrame] = []
        while self._buffer.size >= WINDOW_SAMPLES:
            window, self._buffer = self._buffer[:WINDOW_SAMPLES], self._buffer[WINDOW_SAMPLES:]
            probability = self._model.speech_probability(window)
            if self._speaking:
                self._speaking = probability >= self._threshold - 0.15
            else:
                self._speaking = probability >= self._threshold
            frames.append(VadFrame(self._position_ms, self._speaking, probability))
            self._position_ms += WINDOW_MS
        return frames
