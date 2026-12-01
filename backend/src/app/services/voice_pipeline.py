"""The I/O around the voice domain functions (code-layout.md).

Candidate side, `VoiceInput`: PCM frames -> VAD -> `TurnChunker` decisions ->
each closed chunk uploads to STT *while the candidate keeps talking* -> at the
end of the turn, the chunks are joined, word timings offset to milliseconds
from session start (FR-D-09), billed seconds summed (NFR-19).

Interviewer side, `Speaker`: complete sentences -> TTS one at a time ->
`audio_start` / PCM / `audio_end` frames to the client. It remembers how long
each sentence's audio is, so a barge-in can work out what was actually heard
from the client's playback position (FR-D-05).

No conversation state here: if the socket dies, nothing in this module needs
to survive.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.adapters.gateway.limiter import Priority
from app.adapters.stt.base import STT, Transcript
from app.adapters.tts.base import TTS
from app.adapters.vad.base import VadModel, VadStream
from app.config import Settings
from app.domain.audio import encode_wav, pcm_duration_ms
from app.domain.interview.chunking import (
    ChunkClosed,
    ChunkerConfig,
    Event,
    SpeechStarted,
    TurnChunker,
    TurnEnded,
)

log = logging.getLogger("app.voice")

_PAD_MS = 120  # a little audio either side of a chunk, so the first syllable is not clipped
_BYTES_PER_MS = 32  # 16 kHz * 2 bytes


@dataclass
class CandidateUtterance:
    text: str
    words: list[dict[str, Any]]
    start_ms: int  # session offsets
    end_ms: int
    billed_seconds: int
    confidence: float | None
    stt_tail_ms: int
    pcm: bytes
    model_label: str | None
    flags: dict[str, bool] = field(default_factory=dict)


@dataclass
class _Upload:
    start_ms: int  # stream offset of the uploaded audio (including padding)
    anchor: int  # session ms minus stream ms when the chunk closed
    task: asyncio.Task[Transcript | None]
    finished_at: float | None = None


class VoiceInput:
    def __init__(
        self,
        *,
        vad_model: VadModel,
        stt: STT,
        settings: Settings,
        language: str,
        vocabulary: str,
        clock: Callable[[], int],
    ) -> None:
        self._stt = stt
        self._language = language
        self._vocabulary = vocabulary
        # Stream time (audio received) and session time (server clock) drift
        # apart whenever the client sends nothing, e.g. while the candidate
        # listens to a question. The anchor is re-computed on every frame, so
        # offsets follow the server clock (EC-N-11) and stay aligned with
        # the interviewer turns and the recording mix (FR-D-09).
        self._clock = clock
        self._fed_ms = 0
        self._anchor = clock()
        self._stream = VadStream(vad_model, threshold=settings.vad_threshold)
        self._chunker = TurnChunker(
            ChunkerConfig(
                chunk_pause_ms=settings.chunk_pause_ms,
                min_chunk_ms=settings.min_chunk_ms,
                max_chunk_ms=settings.max_chunk_ms,
                end_of_turn_ms=settings.end_of_turn_ms,
                min_speech_ms=settings.barge_in_min_speech_ms,
            )
        )
        self._ceiling = settings.stt_hard_ceiling_sec
        self._buffer = bytearray()
        self._buffer_start = 0  # stream ms of buffer[0]
        self._uploads: list[_Upload] = []
        self._last_text = ""
        # The audio of each ended turn, cut the moment the turn ends (see feed).
        self._turn_audio: dict[tuple[int, int], bytes] = {}

    @property
    def in_turn(self) -> bool:
        return self._chunker.in_turn

    def feed(self, pcm16: bytes) -> list[Event]:
        self._buffer.extend(pcm16)
        self._fed_ms += len(pcm16) // _BYTES_PER_MS
        # Never backwards: a burst after network jitter must not move offsets
        # earlier than ones already handed out.
        self._anchor = max(self._anchor, self._clock() - self._fed_ms)
        events: list[Event] = []
        for frame in self._stream.feed(pcm16):
            for event in self._chunker.feed(frame.start_ms, frame.is_speech):
                if isinstance(event, ChunkClosed):
                    self._start_upload(event)
                elif isinstance(event, TurnEnded):
                    self._keep_turn_audio(event)
                events.append(event)
        if not self._chunker.in_turn:
            self._trim(keep_ms=600)  # pre-roll only; silence is never uploaded or billed
        return events

    def force_end(self) -> TurnEnded | None:
        ended: TurnEnded | None = None
        for event in self._chunker.force_end():
            if isinstance(event, ChunkClosed):
                self._start_upload(event)
            if isinstance(event, TurnEnded):
                self._keep_turn_audio(event)
                ended = event
        return ended

    def _keep_turn_audio(self, turn: TurnEnded) -> None:
        """Cut the turn's audio now, not in finish(). The browser keeps sending
        frames (silence included), and the very next one trims the buffer back
        to the pre-roll; finish() runs later, in its own task, and would find
        only the last half second of a long answer. Seen live: an 18.9 s answer
        stored as 0.4 s of audio, so the recruiter heard silence."""
        self._turn_audio[(turn.start_ms, turn.end_ms)] = self._slice(turn.start_ms, turn.end_ms)[1]

    def _slice(self, start_ms: int, end_ms: int) -> tuple[int, bytes]:
        start = max(self._buffer_start, start_ms - _PAD_MS)
        end = end_ms + _PAD_MS
        a = (start - self._buffer_start) * _BYTES_PER_MS
        b = (end - self._buffer_start) * _BYTES_PER_MS
        return start, bytes(self._buffer[max(0, a) : max(0, b)])

    def _trim(self, *, keep_ms: int) -> None:
        excess = len(self._buffer) - keep_ms * _BYTES_PER_MS
        if excess > 0:
            excess -= excess % 2
            del self._buffer[:excess]
            self._buffer_start += excess // _BYTES_PER_MS

    def _start_upload(self, chunk: ChunkClosed) -> None:
        start, pcm = self._slice(chunk.start_ms, chunk.end_ms)
        prompt = " ".join(p for p in (self._vocabulary, self._last_sentence()) if p)

        async def upload() -> Transcript | None:
            for attempt in range(2):  # EC-S-11: the same bytes once more, then a marked gap
                try:
                    return await self._stt.transcribe(
                        encode_wav(pcm),
                        language=self._language,
                        prompt=prompt,
                        priority=Priority.LIVE,
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as error:
                    log.warning(
                        "stt chunk failed",
                        extra={"attempt": attempt, "error": type(error).__name__},
                    )
            return None

        upload_record = _Upload(
            start_ms=start, anchor=self._anchor, task=asyncio.create_task(upload())
        )
        upload_record.task.add_done_callback(
            lambda _: setattr(upload_record, "finished_at", time.perf_counter())
        )
        self._uploads.append(upload_record)

    def _last_sentence(self) -> str:
        for upload in reversed(self._uploads):
            if upload.task.done() and not upload.task.cancelled() and upload.task.result():
                text = upload.task.result().text  # type: ignore[union-attr]
                return text.rsplit(".", 2)[-2 if text.endswith(".") else -1][-200:].strip()
        return ""

    async def finish(self, turn: TurnEnded) -> CandidateUtterance:
        """Wait for the chunks (the tail is the only one still running, if
        chunking works) and join them. Raises TimeoutError past the hard
        ceiling (EC-S-03)."""
        ended_at = time.perf_counter()
        uploads, self._uploads = self._uploads, []
        kept = self._turn_audio.pop((turn.start_ms, turn.end_ms), None)
        pcm = kept if kept is not None else self._slice(turn.start_ms, turn.end_ms)[1]
        try:
            results = await asyncio.wait_for(
                asyncio.gather(*(u.task for u in uploads)), timeout=self._ceiling
            )
        except TimeoutError:
            for upload in uploads:
                upload.task.cancel()
            raise
        finally:
            self._trim(keep_ms=600)
        tail_ms = (
            int((max((u.finished_at or ended_at) for u in uploads) - ended_at) * 1000)
            if uploads
            else 0
        )
        texts: list[str] = []
        words: list[dict[str, Any]] = []
        probabilities: list[float] = []
        billed = 0
        flags: dict[str, bool] = {}
        model_label: str | None = None
        for upload, result in zip(uploads, results, strict=True):
            if result is None:
                flags["stt_gap"] = True
                texts.append("[…]")
                continue
            model_label = result.model_label
            billed += result.billed_seconds
            if result.text:
                texts.append(result.text)
            offset = upload.anchor + upload.start_ms
            for word in result.words:
                probabilities.append(word.probability)
                words.append(
                    {
                        "w": word.text,
                        "s": offset + word.start_ms,
                        "e": offset + word.end_ms,
                        "p": round(word.probability, 3),
                    }
                )
        self._last_text = " ".join(texts)
        confidence = round(sum(probabilities) / len(probabilities), 4) if probabilities else None
        return CandidateUtterance(
            text=" ".join(t for t in texts if t).strip(),
            words=words,
            start_ms=self._anchor + turn.start_ms,
            end_ms=self._anchor + turn.end_ms,
            billed_seconds=billed,
            confidence=confidence,
            stt_tail_ms=max(0, tail_ms),
            pcm=pcm,
            model_label=model_label,
            flags=flags,
        )


# ------------------------------------------------------------------ interviewer side

SendJson = Callable[[dict[str, Any]], Awaitable[None]]
SendBytes = Callable[[bytes], Awaitable[None]]


@dataclass
class SentSentence:
    text: str
    offset_ms: int  # from the start of this utterance's audio
    duration_ms: int


class Speaker:
    """One per interviewer utterance. Sentences in, audio frames out, in order."""

    def __init__(
        self,
        *,
        utterance_id: str,
        tts: TTS,
        voice: str,
        language: str,
        send_json: SendJson,
        send_bytes: SendBytes,
        on_first_audio: Callable[[float], None],
    ) -> None:
        self.utterance_id = utterance_id
        self._tts = tts
        self._voice = voice
        self._language = language
        self._send_json = send_json
        self._send_bytes = send_bytes
        self._on_first_audio = on_first_audio
        self.queue: asyncio.Queue[str | None] = asyncio.Queue()
        self.sentences: list[SentSentence] = []
        self.pcm = bytearray()
        self.first_sentence_ms: int | None = None
        self.characters = 0
        self.failed = False
        self.task: asyncio.Task[None] = asyncio.create_task(self._run())

    @property
    def duration_ms(self) -> int:
        return pcm_duration_ms(bytes(self.pcm))

    async def _run(self) -> None:
        index = 0
        while True:
            sentence = await self.queue.get()
            if sentence is None:
                return
            started = time.perf_counter()
            try:
                speech = await self._tts.synthesize(
                    sentence, voice=self._voice, language=self._language, priority=Priority.LIVE
                )
            except asyncio.CancelledError:
                raise
            except Exception as error:
                # EC-S-07: the text was already sent as captions; the rest of
                # this reply is delivered as text, flagged tts_degraded.
                log.warning("tts failed", extra={"error": type(error).__name__})
                self.failed = True
                await self._send_json(
                    {
                        "type": "notice",
                        "code": "tts_degraded",
                        "message": "audio unavailable, showing text",
                    }
                )
                await self._drain()
                return
            self.characters += speech.characters
            if self.first_sentence_ms is None:
                self.first_sentence_ms = int((time.perf_counter() - started) * 1000)
                self._on_first_audio(time.perf_counter())
            self.sentences.append(SentSentence(sentence, self.duration_ms, speech.duration_ms))
            self.pcm.extend(speech.pcm16)
            await self._send_json(
                {
                    "type": "audio_start",
                    "utterance_id": self.utterance_id,
                    "sentence_index": index,
                    "sample_rate": speech.sample_rate,
                    "bytes": len(speech.pcm16),
                    "text": sentence,
                }
            )
            await self._send_bytes(speech.pcm16)
            await self._send_json(
                {"type": "audio_end", "utterance_id": self.utterance_id, "sentence_index": index}
            )
            index += 1

    async def _drain(self) -> None:
        while not self.queue.empty():
            self.queue.get_nowait()

    async def finish(self) -> None:
        await self.queue.put(None)
        with contextlib.suppress(asyncio.CancelledError):
            await self.task

    def cancel(self) -> None:
        self.task.cancel()

    def heard(self, played_ms: int) -> tuple[str, int]:
        """(text actually heard, ms heard). Whole sentences before the cut, plus
        the share of words of the sentence that was playing."""
        played_ms = max(0, min(played_ms, self.duration_ms))
        parts: list[str] = []
        for sentence in self.sentences:
            if sentence.offset_ms + sentence.duration_ms <= played_ms:
                parts.append(sentence.text)
                continue
            if sentence.offset_ms < played_ms:
                fraction = (played_ms - sentence.offset_ms) / max(1, sentence.duration_ms)
                words = sentence.text.split()
                cut = int(len(words) * fraction)
                if cut:
                    parts.append(" ".join(words[:cut]) + " …")
            break
        return " ".join(parts), played_ms


def heard_ms_estimate(first_audio_at: float | None, now: float) -> int:
    return 0 if first_audio_at is None else int((now - first_audio_at) * 1000)


def is_speech_start(event: Event) -> bool:
    return isinstance(event, SpeechStarted)
