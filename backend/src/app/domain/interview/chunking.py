"""VAD frames -> where an STT chunk closes and where the candidate's turn ends.

ADR-0012: the gateway takes whole files, and its STT time grows with audio
length, so the answer is uploaded in pause-bounded chunks *while the
candidate is still talking*; only the tail chunk is on the critical path.

Three independent settings (NFR-03), all milliseconds:
- chunk_pause    (~250): a pause this long may close a chunk...
- min_chunk      (~2000): ...but only if the chunk is at least this long,
  so a breath does not produce a 300 ms upload billed as a whole second;
- end_of_turn    (300-2000, 1200 in config): a pause this long ends the turn.
Plus max_chunk (25 000), a hard cap so one monologue never becomes one huge upload.
chunk_pause must be shorter than end_of_turn (FAIR-10), or chunking
degenerates to one upload per answer; config.py enforces it.

Pure: frames in, events out. The voice pipeline does the I/O.
"""

from __future__ import annotations

from dataclasses import dataclass

FRAME_MS = 32


@dataclass(frozen=True)
class ChunkerConfig:
    chunk_pause_ms: int = 250
    min_chunk_ms: int = 2_000
    max_chunk_ms: int = 25_000
    end_of_turn_ms: int = 600
    min_speech_ms: int = 160  # this much speech starts a turn (and is what barge-in reacts to)


@dataclass(frozen=True)
class SpeechStarted:
    at_ms: int


@dataclass(frozen=True)
class ChunkClosed:
    start_ms: int
    end_ms: int
    reason: str  # pause | cap | turn_end


@dataclass(frozen=True)
class TurnEnded:
    start_ms: int
    end_ms: int


Event = SpeechStarted | ChunkClosed | TurnEnded


class TurnChunker:
    def __init__(self, config: ChunkerConfig) -> None:
        self.config = config
        self._in_turn = False
        self._speech_run = 0
        self._speech_run_start = 0
        self._silence_run = 0
        self._turn_start = 0
        self._chunk_start: int | None = None
        self._last_speech_end = 0

    @property
    def in_turn(self) -> bool:
        return self._in_turn

    def feed(self, start_ms: int, is_speech: bool) -> list[Event]:
        events: list[Event] = []
        end_ms = start_ms + FRAME_MS
        if not self._in_turn:
            if is_speech:
                if self._speech_run == 0:
                    self._speech_run_start = start_ms
                self._speech_run += FRAME_MS
                if self._speech_run >= self.config.min_speech_ms:
                    self._in_turn = True
                    self._turn_start = self._speech_run_start
                    self._chunk_start = self._speech_run_start
                    self._last_speech_end = end_ms
                    self._silence_run = 0
                    events.append(SpeechStarted(self._speech_run_start))
            else:
                self._speech_run = 0
            return events

        if is_speech:
            if self._chunk_start is None:
                self._chunk_start = start_ms  # speech resumed after a closed chunk
            self._silence_run = 0
            self._last_speech_end = end_ms
        else:
            self._silence_run += FRAME_MS

        if self._chunk_start is not None:
            length = self._last_speech_end - self._chunk_start
            if (
                self._silence_run >= self.config.chunk_pause_ms
                and length >= self.config.min_chunk_ms
            ):
                events.append(ChunkClosed(self._chunk_start, self._last_speech_end, "pause"))
                self._chunk_start = None
            elif end_ms - self._chunk_start >= self.config.max_chunk_ms:
                events.append(ChunkClosed(self._chunk_start, end_ms, "cap"))
                self._chunk_start = end_ms if is_speech else None

        if self._silence_run >= self.config.end_of_turn_ms:
            if self._chunk_start is not None and self._last_speech_end > self._chunk_start:
                events.append(ChunkClosed(self._chunk_start, self._last_speech_end, "turn_end"))
            events.append(TurnEnded(self._turn_start, self._last_speech_end))
            self._reset()
        return events

    def force_end(self) -> list[Event]:
        """Close whatever is open (socket closing mid-answer, EC-N-01)."""
        if not self._in_turn:
            return []
        events: list[Event] = []
        if self._chunk_start is not None and self._last_speech_end > self._chunk_start:
            events.append(ChunkClosed(self._chunk_start, self._last_speech_end, "turn_end"))
        events.append(TurnEnded(self._turn_start, self._last_speech_end))
        self._reset()
        return events

    def _reset(self) -> None:
        self._in_turn = False
        self._speech_run = 0
        self._silence_run = 0
        self._chunk_start = None
