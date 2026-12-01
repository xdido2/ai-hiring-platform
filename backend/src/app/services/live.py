"""One live interview connection: the orchestration behind the WebSocket.

api/ws/interview.py is transport only (code-layout.md rule 3): it parses
frames and calls the methods here. This class holds only *ephemeral*
per-connection state (VAD buffers, the utterance being played, timers).
Everything that must survive a dropped socket is in Postgres (turns, session
row) or in the LangGraph checkpoint (the conversation), which is why a
refresh resumes at the same question (FR-D-06) and a kill -9 of the API loses
at most the in-flight turn (NFR-07): `_recover` finishes or replays it.

A turn, end to end (sequences §3):
  candidate text / speech -> candidate turn row -> graph run (streams tokens)
  -> interviewer text to the client, sentences to TTS (voice) -> interviewer
  turn row -> session projections -> maybe end of interview.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

from arq.connections import ArqRedis
from redis.asyncio import Redis
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters.gateway.limiter import Priority
from app.adapters.registry import Providers
from app.adapters.tts.base import Speech
from app.config import Settings
from app.db.models import Application, InterviewSession, InterviewTurn, Job, RubricCriterion
from app.domain.audio import encode_wav, pcm_duration_ms
from app.domain.enums import InterviewMode, InterviewPhase, SessionEndReason, TurnSpeaker
from app.domain.interview.chunking import SpeechStarted, TurnEnded
from app.domain.interview.sentences import SentenceSplitter
from app.domain.interview.state import Pending
from app.domain.text.language import guess_language
from app.graphs.interview.state import InterviewContext
from app.observability.logging import session_id_var
from app.services import capacity
from app.services import interview_session as sessions
from app.services.voice_pipeline import CandidateUtterance, Speaker, VoiceInput

log = logging.getLogger("app.live")

# kind -> the node that produced it, for rewriting a truncated message in the
# checkpoint with aupdate_state(as_node=...). Only nodes whose next step is END
# are safe to replay as; a "closing" can come from wrap_up, whose edge is
# conditional, so it is never rewritten (its turn row still records the cut).
_NODE_FOR_KIND = {
    "greet": "greet",
    "followup": "ask_followup",
    "cv_probe": "probe_cv",
    "question": "next_criterion",
    "repeat": "repeat_question",
    "nudge": "handle_silence",
    "rephrase": "handle_silence",
    "wrap_up": "wrap_up",
}


class Transport(Protocol):
    async def send_json(self, data: dict[str, Any]) -> None: ...
    async def send_bytes(self, data: bytes) -> None: ...
    async def close(self, code: int, reason: str) -> None: ...


@dataclass
class LiveDeps:
    settings: Settings
    sessionmaker: async_sessionmaker[AsyncSession]
    redis: Redis
    queue: ArqRedis | None
    providers: Providers
    graph: Any


@dataclass
class _Utterance:
    id: str
    kind: str
    started_ms: int
    started_at: float
    ttft_ms: int | None = None
    speaker: Speaker | None = None
    splitter: SentenceSplitter = field(default_factory=SentenceSplitter)
    first_audio_at: float | None = None
    turn_id: uuid.UUID | None = None
    message: dict[str, Any] | None = None
    interrupted: bool = False
    played_ms: int | None = None


class LiveSessions:
    """Registry of open connections in this process, for shutdown."""

    def __init__(self) -> None:
        self._open: dict[uuid.UUID, LiveInterview] = {}

    def add(self, live: LiveInterview) -> None:
        self._open[live.session_id] = live

    def remove(self, live: LiveInterview) -> None:
        if self._open.get(live.session_id) is live:
            del self._open[live.session_id]

    async def close_all(self) -> None:
        for live in list(self._open.values()):
            with contextlib.suppress(Exception):
                await live.close(reason="server shutting down")


class LiveInterview:
    def __init__(self, deps: LiveDeps, session_id: uuid.UUID, transport: Transport) -> None:
        self.deps = deps
        self.session_id = session_id
        self.transport = transport
        self.owner = uuid.uuid4().hex
        self.ended = False
        self.closed = False
        self._tasks: set[asyncio.Task[Any]] = set()
        self._turn_lock = asyncio.Lock()
        self._question_at = time.monotonic()
        self._stop_event: asyncio.Event | None = None
        self._current: _Utterance | None = None  # the utterance being generated or played
        self._voice: VoiceInput | None = None
        self._ack: list[Speech] = []
        self._ack_index = 0
        self._dropped_frames = 0
        self._tts_failures = 0
        self._usage = {"prompt": 0, "completion": 0, "stt_seconds": 0, "tts_chars": 0}
        # "Still talking" handling: see _barge_in.
        # From the end of a spoken turn until the first sound of the reply,
        # new speech means the answer was not over (see _hold).
        self._awaiting_reply = False
        self._hold_reply = False
        # Silence clock (EC-B-01): is the candidate mid-utterance, and when was
        # the last sign of life (speech or typing).
        self._speaking = False
        self._last_heard = time.monotonic()
        self._fork_from: str | None = None
        self._run_candidate: tuple[InterviewTurn, CandidateUtterance] | None = None
        self._merge_into: tuple[InterviewTurn, CandidateUtterance] | None = None

    # ------------------------------------------------------------- lifecycle

    @property
    def _config(self) -> dict[str, Any]:
        return {"configurable": {"thread_id": self.session.thread_id}}

    async def open(self) -> None:
        settings = self.deps.settings
        async with self.deps.sessionmaker() as db:
            self.session, reconnect = await sessions.connect(
                db, self.deps.redis, settings, self.session_id, self.owner
            )
            application = await db.get(Application, self.session.application_id)
            assert application is not None
            self.application = application
            job = await db.get(Job, application.job_id)
            assert job is not None
            self.job = job
            criteria = (
                (
                    await db.execute(
                        select(RubricCriterion)
                        .where(RubricCriterion.rubric_id == self.session.rubric_id)
                        .order_by(RubricCriterion.order_index)
                    )
                )
                .scalars()
                .all()
            )
            self.criteria = list(criteria)
            turns = await sessions.transcript(db, self.session_id)
        session_id_var.set(str(self.session_id))
        self.voice_mode = self.session.effective_mode is InterviewMode.voice
        state = (await self.deps.graph.aget_state(self._config)).values
        await self.transport.send_json(
            {
                "type": "ready",
                "session_id": str(self.session_id),
                "mode": self.session.effective_mode.value,
                "language": self.session.language.value,
                "phase": state.get("phase", "intro"),
                "resumed": bool(state.get("messages")),
                "transcript": [
                    {"turn_index": t.turn_index, "speaker": t.speaker.value, "text": t.text}
                    for t in turns
                    if t.speaker is not TurnSpeaker.system
                ],
                "remaining": {
                    "turns": self.session.max_turns - int(state.get("turn_count", 0)),
                    "seconds": self.session.max_duration_sec - int(state.get("elapsed_sec", 0)),
                },
            }
        )
        self._spawn(self._heartbeat_loop())
        self._spawn(self._control_loop())
        if self.voice_mode:
            self._start_voice_input()
            self._spawn(self._silence_loop())
            if settings.ack_enabled:
                self._spawn(self._prepare_ack_clips())
        if not state.get("messages"):
            self._spawn(self._run_turn(graph_input={"init": self._init_payload()}))
        else:
            self._spawn(self._recover(state))
        log.info("interview connected", extra={"reconnect": reconnect})

    async def close(self, *, reason: str = "client closed") -> None:
        if self.closed:
            return
        self.closed = True
        if self._voice is not None and not self.ended:
            ended = self._voice.force_end()
            if ended is not None:
                # EC-N-01: a half-given answer is kept as a turn marked incomplete.
                with contextlib.suppress(Exception):
                    utterance = await self._voice.finish(ended)
                    if utterance.text:
                        utterance.flags["incomplete"] = True
                        await self._save_candidate_turn(utterance)
        for task in list(self._tasks):
            task.cancel()
        for task in list(self._tasks):
            with contextlib.suppress(BaseException):
                await task
        if not self.ended:
            await sessions.disconnect(
                self.deps.sessionmaker,
                self.deps.redis,
                self.deps.settings,
                self.session_id,
                self.owner,
            )
        else:
            await capacity.release_lock(self.deps.redis, self.session_id, self.owner)
        log.info("interview disconnected", extra={"reason": reason})

    def _spawn(self, coroutine: Awaitable[Any]) -> asyncio.Task[Any]:
        task = asyncio.ensure_future(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._task_done)
        return task

    def _task_done(self, task: asyncio.Task[Any]) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            log.error("live task failed", exc_info=task.exception())

    def _init_payload(self) -> dict[str, Any]:
        settings = self.deps.settings
        return {
            "session_id": str(self.session_id),
            "job_title": self.job.title,
            "persona": self.job.interviewer_persona,
            "language": self.session.language.value,
            "mode": self.session.effective_mode.value,
            "max_turns": self.session.max_turns,
            "max_duration_sec": self.session.max_duration_sec,
            "max_followups": settings.max_followups_per_criterion,
            "max_cv_probes": settings.max_cv_probes,
            "max_silence_nudges": settings.max_silence_nudges,
            "cv_profile": self.application.cv_profile or {},
            "probing_topics": self.application.probing_topics or [],
            "criteria": [
                {
                    "id": str(c.id),
                    "code": c.code,
                    "title": c.title,
                    "kind": c.kind.value,
                    "weight": float(c.weight),
                    "probe_hint": c.probe_hint,
                }
                for c in self.criteria
            ],
        }

    async def _recover(self, state: dict[str, Any]) -> None:
        """Resume after a refresh or a crash (FR-D-06, NFR-07)."""
        snapshot = await self.deps.graph.aget_state(self._config)
        if snapshot.next:
            # The API died mid-run: LangGraph continues the pending node(s).
            await self._run_turn(graph_input=None)
            return
        async with self.deps.sessionmaker() as db:
            turns = await sessions.transcript(db, self.session_id)
        answered = {
            m.get("turn_index") for m in state.get("messages") or [] if m["role"] == "candidate"
        }
        unanswered = [
            t
            for t in turns
            if t.speaker is TurnSpeaker.candidate
            and t.turn_index not in answered
            and not (t.flags or {}).get("incomplete")
            and t.text
        ]
        if unanswered and state.get("phase") != "ended":
            # The answer reached the database but not the checkpoint.
            turn = unanswered[-1]
            await self._run_turn(
                graph_input={"pending": self._pending(turn.text or "", "answer", turn.turn_index)}
            )
            return
        if state.get("phase") == "ended":
            await self._finish(SessionEndReason(state.get("end_reason") or "completed"))
            return
        # Nothing in flight: say the last question again (sequences §4).
        last = next(
            (m for m in reversed(state.get("messages") or []) if m["role"] == "interviewer"), None
        )
        if last is not None:
            await self._redeliver(last["text"], last["id"])

    # ------------------------------------------------------------- inputs

    async def handle_text(self, text: str) -> None:
        text = text.strip()[:4000]
        if not text or self.ended:
            return
        self._last_heard = time.monotonic()
        self._spawn(self._candidate_text(text))

    async def handle_control(self, action: str) -> None:
        if self.ended:
            return
        if action == "repeat":
            self._spawn(self._submit(None, "repeat"))
        elif action == "stop":
            self._spawn(self._submit(None, "stop"))
        elif action == "switch_to_text":
            await self._switch_to_text("candidate_request")

    async def handle_playback(self, utterance_id: str, event: str, played_ms: int | None) -> None:
        current = self._current
        if current is None or current.id != utterance_id:
            return
        if played_ms is not None:
            current.played_ms = played_ms
        if event == "ended":
            self._current = None
            self._question_at = time.monotonic()

    async def handle_audio(self, pcm16: bytes) -> None:
        if self._voice is None or self.ended:
            return
        # EC-M-06: malformed frames are dropped and counted, never parsed further.
        if len(pcm16) % 2 or len(pcm16) > self.deps.settings.sample_rate * 2:
            self._dropped_frames += 1
            if self._dropped_frames > self.deps.settings.max_dropped_frames_per_turn:
                await self.transport.close(4400, "too many invalid audio frames")
            return
        for event in self._voice.feed(pcm16):
            if isinstance(event, SpeechStarted):
                self._speaking = True
                self._last_heard = time.monotonic()
                await self.transport.send_json({"type": "listening"})
                if self._awaiting_reply:
                    await self._hold()
                elif self._current is not None:
                    await self._barge_in()
            elif isinstance(event, TurnEnded):
                self._speaking = False
                self._last_heard = time.monotonic()
                self._dropped_frames = 0
                self._awaiting_reply = True
                self._spawn(self._candidate_speech(event))

    # ------------------------------------------------------------- candidate turns

    def _pending(self, text: str, intent: str, turn_index: int | None) -> Pending:
        elapsed = min(
            int(time.monotonic() - self._question_at), self.deps.settings.answer_elapsed_cap_sec
        )
        return Pending(
            text=text,
            intent=intent,  # type: ignore[typeddict-item]
            elapsed_sec=elapsed,
            turn_index=turn_index,
        )

    async def _candidate_text(self, text: str) -> None:
        async def prepare() -> dict[str, Any] | None:
            self._run_candidate = None  # a typed answer is never "still being spoken"
            async with self.deps.sessionmaker() as db:
                session = await db.get(InterviewSession, self.session_id)
                assert session is not None
                turn = await sessions.add_turn(
                    db,
                    session,
                    TurnSpeaker.candidate,
                    text,
                    started_ms=sessions.offset_ms(session),
                    flags=self._language_flags(text),
                )
                await db.commit()
            await self.transport.send_json(
                {"type": "turn_committed", "turn_index": turn.turn_index, "text": text}
            )
            return {"pending": self._pending(text, "answer", turn.turn_index)}

        await self._run_turn(prepare=prepare)

    async def _candidate_speech(self, ended: TurnEnded) -> None:
        assert self._voice is not None
        self._spawn(self._play_ack())  # latency hiding (ADR-0012); a no-op unless ack_enabled
        try:
            utterance = await self._voice.finish(ended)
        except TimeoutError:
            # EC-S-03: past the hard ceiling, ask for a repeat rather than wait.
            await self._system_note("stt_timeout")
            await self._submit(None, "repeat")
            return
        self._usage["stt_seconds"] += utterance.billed_seconds
        words = len(utterance.text.split())
        if not utterance.text or (
            utterance.confidence is not None
            and utterance.confidence < self.deps.settings.low_stt_confidence
            and words < 3
        ):
            # EC-S-01/02: never store an empty or garbled answer; ask again.
            utterance.flags["unintelligible"] = True
            await self._save_candidate_turn(utterance)
            await self._submit(None, "repeat")
            return

        async def prepare() -> dict[str, Any] | None:
            merge, self._merge_into = self._merge_into, None
            if merge is not None:
                turn, combined = await self._extend_candidate_turn(merge, utterance)
            else:
                turn, combined = await self._save_candidate_turn(utterance), utterance
            if self._hold_reply:
                # The candidate resumed before the reply even started: keep
                # this part and wait for the rest; no graph run for a fragment.
                self._hold_reply = False
                self._merge_into = (turn, combined)
                return None
            self._run_candidate = (turn, combined)
            await self.transport.send_json(
                {"type": "turn_committed", "turn_index": turn.turn_index, "text": combined.text}
            )
            return {"pending": self._pending(combined.text, "answer", turn.turn_index)}

        await self._run_turn(prepare=prepare)

    async def _extend_candidate_turn(
        self, merge: tuple[InterviewTurn, CandidateUtterance], more: CandidateUtterance
    ) -> tuple[InterviewTurn, CandidateUtterance]:
        """The candidate kept talking after a pause the VAD took for the end of
        the turn: one answer, one turn row, one checkpoint message."""
        turn, first = merge
        combined = CandidateUtterance(
            text=f"{first.text} {more.text}".strip(),
            words=[*first.words, *more.words],
            start_ms=first.start_ms,
            end_ms=more.end_ms,
            billed_seconds=more.billed_seconds,
            confidence=more.confidence if first.confidence is None else first.confidence,
            stt_tail_ms=more.stt_tail_ms,
            pcm=first.pcm + more.pcm,
            model_label=more.model_label,
            flags={**first.flags, **more.flags, "continued": True},
        )
        key = turn.audio_object_key
        flags = dict(combined.flags)
        if key is not None:
            try:  # overwrite the same object: never append (EC-N-10)
                await self.deps.providers.storage.put(
                    self.deps.settings.bucket_audio, key, encode_wav(combined.pcm), "audio/wav"
                )
            except Exception as error:
                log.warning("turn audio not stored", extra={"error": type(error).__name__})
                key, flags["audio_missing"] = None, True
        async with self.deps.sessionmaker() as db:
            await db.execute(
                update(InterviewTurn)
                .where(InterviewTurn.id == turn.id)
                .values(
                    text=combined.text,
                    ended_ms=combined.end_ms,
                    words=combined.words,
                    stt_tail_ms=combined.stt_tail_ms,
                    audio_object_key=key,
                    flags=flags,
                )
            )
            await db.execute(
                update(InterviewSession)
                .where(InterviewSession.id == self.session_id)
                .values(
                    stt_billed_seconds=InterviewSession.stt_billed_seconds + more.billed_seconds
                )
            )
            await db.commit()
            refreshed = await db.get(InterviewTurn, turn.id)
            assert refreshed is not None
        return refreshed, combined

    async def _save_candidate_turn(self, utterance: CandidateUtterance) -> InterviewTurn:
        settings = self.deps.settings
        key = f"sessions/{self.session_id}/candidate-{uuid.uuid4().hex[:12]}.wav"
        flags = {**utterance.flags, **self._language_flags(utterance.text)}
        try:
            await self.deps.providers.storage.put(
                settings.bucket_audio, key, encode_wav(utterance.pcm), "audio/wav"
            )
        except Exception as error:
            # EC-D-01: the transcript survives, the turn says its audio did not.
            log.warning("turn audio not stored", extra={"error": type(error).__name__})
            key, flags["audio_missing"] = None, True  # type: ignore[assignment]
        async with self.deps.sessionmaker() as db:
            session = await db.get(InterviewSession, self.session_id)
            assert session is not None
            turn = await sessions.add_turn(
                db,
                session,
                TurnSpeaker.candidate,
                utterance.text or None,
                started_ms=utterance.start_ms,
                ended_ms=utterance.end_ms,
                words=utterance.words,
                stt_confidence=Decimal(str(utterance.confidence))
                if utterance.confidence is not None
                else None,
                stt_model=utterance.model_label,
                stt_tail_ms=utterance.stt_tail_ms,
                audio_object_key=key,
                flags=flags,
            )
            await db.execute(
                update(InterviewSession)
                .where(InterviewSession.id == self.session_id)
                .values(
                    stt_billed_seconds=InterviewSession.stt_billed_seconds
                    + utterance.billed_seconds
                )
            )
            await db.commit()
        self._usage["stt_seconds"] = 0
        return turn

    async def _submit(self, text: str | None, intent: str) -> None:
        await self._run_turn(graph_input={"pending": self._pending(text or "", intent, None)})

    def _language_flags(self, text: str) -> dict[str, bool]:
        guess = guess_language(text) if len(text) > 40 else None
        return {"language_mismatch": True} if guess and guess != self.session.language.value else {}

    # ------------------------------------------------------------- the turn

    async def _run_turn(
        self,
        *,
        graph_input: dict[str, Any] | None = None,
        prepare: Callable[[], Awaitable[dict[str, Any] | None]] | None = None,
    ) -> None:
        """One turn at a time per connection. `prepare` (writing the candidate
        turn row) runs inside the lock, so an answer typed while the previous
        reply is still being saved is stored after it, never before it."""
        async with self._turn_lock:
            if self.ended:
                return
            if prepare is not None:
                graph_input = await prepare()
                if graph_input is None:
                    return
            config = self._config
            if self._fork_from is not None:
                # Re-run the turn from the checkpoint *before* the abandoned
                # reply: LangGraph forks the thread there, and the abandoned
                # branch is simply never continued.
                config = {
                    "configurable": {**config["configurable"], "checkpoint_id": self._fork_from}
                }
                pre_checkpoint: str | None = self._fork_from
                self._fork_from = None
            else:
                snapshot = await self.deps.graph.aget_state(config)
                pre_checkpoint = snapshot.config["configurable"].get("checkpoint_id")
            if prepare is None:
                self._run_candidate = None
            stop = asyncio.Event()
            self._stop_event = stop
            context = InterviewContext(
                llm=self.deps.providers.llm,
                llm_retries=self.deps.settings.llm_retries,
                stop_event=stop,
            )
            utterances: dict[str, _Utterance] = {}
            try:
                async for chunk in self._stream(graph_input, context, config):
                    await self._on_event(chunk, utterances)
            finally:
                self._stop_event = None
            for utterance in utterances.values():
                if utterance.speaker is not None:
                    await utterance.speaker.finish()
                    await self.transport.send_json(
                        {
                            "type": "speech_end",
                            "utterance_id": utterance.id,
                            "duration_ms": utterance.speaker.duration_ms,
                        }
                    )
            if self._hold_reply and self._run_candidate is not None:
                # Nothing of this reply was heard: drop it, and re-run the turn
                # from the checkpoint before it once the answer is complete.
                self._fork_from = pre_checkpoint
                self._merge_into = self._run_candidate
                self._hold_reply = False
                log.info("reply abandoned: the candidate was still talking")
                return
            await self._persist_run(utterances)
            self._awaiting_reply = False

    async def _stream(
        self, graph_input: dict[str, Any] | None, context: InterviewContext, config: dict[str, Any]
    ) -> AsyncIterator[dict[str, Any]]:
        async for chunk in self.deps.graph.astream(
            graph_input,
            config,
            stream_mode="custom",
            context=context,
            durability="sync",  # the checkpoint is on disk before the next step starts (FR-D-07)
        ):
            yield chunk

    async def _on_event(self, chunk: dict[str, Any], utterances: dict[str, _Utterance]) -> None:
        kind = chunk.get("type")
        if kind == "utterance_start":
            utterance = _Utterance(
                id=chunk["id"],
                kind=chunk["kind"],
                started_ms=sessions.offset_ms(self.session),
                started_at=time.perf_counter(),
            )
            utterances[utterance.id] = utterance
            self._current = utterance
            await self.transport.send_json(
                {"type": "utterance_start", "utterance_id": utterance.id, "kind": utterance.kind}
            )
            if self.voice_mode:
                utterance.speaker = self._make_speaker(utterance)
        elif kind == "token":
            utterance = utterances[chunk["id"]]
            await self.transport.send_json(
                {"type": "interviewer_text", "utterance_id": utterance.id, "delta": chunk["text"]}
            )
            if utterance.speaker is not None and not utterance.interrupted:
                for sentence in utterance.splitter.feed(chunk["text"]):
                    await utterance.speaker.queue.put(sentence)
        elif kind == "ttft":
            utterances[chunk["id"]].ttft_ms = int(chunk["ms"])
        elif kind == "usage":
            self._usage["prompt"] += int(chunk.get("prompt") or 0)
            self._usage["completion"] += int(chunk.get("completion") or 0)
        elif kind == "utterance_end":
            utterance = utterances[chunk["id"]]
            if utterance.speaker is not None and not utterance.interrupted:
                for sentence in utterance.splitter.flush():
                    await utterance.speaker.queue.put(sentence)
            await self.transport.send_json({"type": "utterance_end", "utterance_id": utterance.id})
            if not self.voice_mode:
                self._current = None
                self._question_at = time.monotonic()

    def _make_speaker(self, utterance: _Utterance) -> Speaker:
        def first_audio(at: float) -> None:
            utterance.first_audio_at = at
            self._awaiting_reply = False

        return Speaker(
            utterance_id=utterance.id,
            tts=self.deps.providers.tts,
            voice=self.job.interviewer_voice_id or self.deps.settings.tts_default_voice,
            language=self.session.language.value,
            send_json=self.transport.send_json,
            send_bytes=self.transport.send_bytes,
            on_first_audio=first_audio,
        )

    async def _persist_run(self, utterances: dict[str, _Utterance]) -> None:
        settings = self.deps.settings
        state = (await self.deps.graph.aget_state(self._config)).values
        by_id = {m["id"]: m for m in state.get("messages") or []}
        async with self.deps.sessionmaker() as db:
            session = await db.get(InterviewSession, self.session_id, with_for_update=True)
            assert session is not None
            for utterance in utterances.values():
                message = by_id.get(utterance.id)
                if message is None:
                    continue
                speaker = utterance.speaker
                flags = dict(message.get("flags") or {})
                audio_key = None
                duration = 0
                if speaker is not None:
                    self._usage["tts_chars"] += speaker.characters
                    duration = speaker.duration_ms
                    if speaker.failed:
                        flags["tts_degraded"] = True
                        self._tts_failures += 1
                    if speaker.pcm:
                        audio_key = (
                            f"sessions/{self.session_id}/interviewer-{utterance.id[:12]}.wav"
                        )
                        try:
                            await self.deps.providers.storage.put(
                                settings.bucket_audio,
                                audio_key,
                                encode_wav(bytes(speaker.pcm)),
                                "audio/wav",
                            )
                        except Exception as error:
                            log.warning(
                                "turn audio not stored", extra={"error": type(error).__name__}
                            )
                            audio_key, flags["audio_missing"] = None, True
                turn = await sessions.add_turn(
                    db,
                    session,
                    TurnSpeaker.interviewer,
                    message["text"],
                    started_ms=utterance.started_ms,
                    ended_ms=utterance.started_ms + duration,
                    criterion_id=uuid.UUID(message["criterion_id"])
                    if message.get("criterion_id")
                    else None,
                    flags=flags,
                    audio_object_key=audio_key,
                    llm_ttft_ms=utterance.ttft_ms,
                    tts_first_sentence_ms=speaker.first_sentence_ms if speaker else None,
                )
                utterance.turn_id = turn.id
                utterance.message = message
            session.phase = InterviewPhase(state.get("phase", "intro"))
            session.turn_count = int(state.get("turn_count", 0))
            session.elapsed_sec = int(state.get("elapsed_sec", 0))
            session.llm_prompt_tokens += self._usage["prompt"]
            session.llm_completion_tokens += self._usage["completion"]
            session.tts_characters += self._usage["tts_chars"]
            session.provider_cost_usd = self._cost(session)
            session.last_activity_at = sessions._now()
            self._usage = {"prompt": 0, "completion": 0, "stt_seconds": 0, "tts_chars": 0}
            await db.commit()
        for utterance in utterances.values():
            if utterance.interrupted:
                await self._commit_truncation(utterance)
        if self._tts_failures >= 2 and self.voice_mode:
            await self._switch_to_text("tts_failures")
        if state.get("phase") == "ended":
            await self._finish(SessionEndReason(state.get("end_reason") or "completed"))

    def _cost(self, session: InterviewSession) -> Decimal:
        s = self.deps.settings
        return (
            Decimal(session.llm_prompt_tokens) / 1000 * s.price_llm_prompt_per_1k
            + Decimal(session.llm_completion_tokens) / 1000 * s.price_llm_completion_per_1k
            + Decimal(session.stt_billed_seconds) * s.price_stt_per_sec
            + Decimal(session.tts_characters) / 1000 * s.price_tts_per_1k_chars
        ).quantize(Decimal("0.000001"))

    # ------------------------------------------------------------- barge-in

    async def _hold(self) -> None:
        """Speech before a single sound of the reply was played: the pause the
        VAD took for the end of the turn was only a pause (seen live: the
        gateway's TTS, like people, pauses between sentences for longer than
        end_of_turn_ms). Nothing was heard, so this is not a barge-in on a
        question; it is the same answer going on. Stop the reply wherever it
        is (STT tail, LLM, TTS), keep the question clock, merge what comes
        next into the same turn."""
        self._hold_reply = True
        if self._stop_event is not None:
            self._stop_event.set()
        current = self._current
        if current is not None:
            current.interrupted = True
            if current.speaker is not None:
                current.speaker.cancel()
            await self.transport.send_json(
                {"type": "playback_cancelled", "utterance_id": current.id}
            )
            self._current = None

    async def _barge_in(self) -> None:
        """EC-B-04: stop playback, cancel TTS and the LLM in flight, and record
        the interviewer turn as truncated to what was actually heard."""
        current = self._current
        if current is None or current.interrupted:
            return
        if (
            current.speaker is not None
            and current.first_audio_at is not None
            and current.speaker.task.done()
            and (time.perf_counter() - current.first_audio_at) * 1000
            > current.speaker.duration_ms + 300
        ):
            # Playback already finished (the client never said so): speech now
            # is an answer, not an interruption.
            self._current = None
            return
        current.interrupted = True
        if self._stop_event is not None:
            self._stop_event.set()  # the speaking node stops reading the LLM stream
        if current.speaker is not None:
            current.speaker.cancel()
        await self.transport.send_json({"type": "playback_cancelled", "utterance_id": current.id})
        if current.played_ms is None and current.first_audio_at is not None:
            current.played_ms = int((time.perf_counter() - current.first_audio_at) * 1000)
        self._current = None
        self._question_at = time.monotonic()
        if current.turn_id is not None:  # the run already finished: patch the row now
            await self._commit_truncation(current)

    async def _commit_truncation(self, utterance: _Utterance) -> None:
        if utterance.turn_id is None or utterance.message is None:
            return
        heard, heard_ms = (
            utterance.speaker.heard(utterance.played_ms or 0) if utterance.speaker else ("", 0)
        )
        async with self.deps.sessionmaker() as db:
            await db.execute(
                update(InterviewTurn)
                .where(InterviewTurn.id == utterance.turn_id)
                .values(
                    text=heard or None,
                    was_interrupted=True,
                    truncated_at_ms=utterance.started_ms + heard_ms,
                    ended_ms=utterance.started_ms + heard_ms,
                )
            )
            await db.commit()
        node = _NODE_FOR_KIND.get(utterance.kind)
        if node is not None:
            message = {**utterance.message, "text": heard, "interrupted": True}
            with contextlib.suppress(Exception):
                await self.deps.graph.aupdate_state(
                    self._config, {"messages": [message]}, as_node=node
                )

    # ------------------------------------------------------------- helpers

    async def _redeliver(self, text: str, message_id: str) -> None:
        utterance_id = f"{message_id}-again"
        await self.transport.send_json(
            {"type": "utterance_start", "utterance_id": utterance_id, "kind": "repeat"}
        )
        await self.transport.send_json(
            {"type": "interviewer_text", "utterance_id": utterance_id, "delta": text}
        )
        if self.voice_mode:
            utterance = _Utterance(
                utterance_id, "repeat", sessions.offset_ms(self.session), time.perf_counter()
            )
            utterance.speaker = self._make_speaker(utterance)
            self._current = utterance
            for sentence in SentenceSplitter().feed(text + " ") or [text]:
                await utterance.speaker.queue.put(sentence)
            await utterance.speaker.finish()
            await self.transport.send_json(
                {
                    "type": "speech_end",
                    "utterance_id": utterance_id,
                    "duration_ms": utterance.speaker.duration_ms,
                }
            )
        await self.transport.send_json({"type": "utterance_end", "utterance_id": utterance_id})
        self._question_at = time.monotonic()

    def _start_voice_input(self) -> None:
        vocabulary = " ".join(
            [
                self.job.title,
                *(c.title for c in self.criteria),
                *((c.probe_hint or "") for c in self.criteria),
            ]
        )[:400]
        self._voice = VoiceInput(
            vad_model=self.deps.providers.vad_factory(),
            stt=self.deps.providers.stt,
            settings=self.deps.settings,
            language=self.session.language.value,
            vocabulary=vocabulary,
            clock=lambda: sessions.offset_ms(self.session),
        )

    async def _prepare_ack_clips(self) -> None:
        voice = self.job.interviewer_voice_id or self.deps.settings.tts_default_voice
        for phrase in self.deps.settings.ack_phrases:
            with contextlib.suppress(Exception):
                self._ack.append(
                    await self.deps.providers.tts.synthesize(
                        phrase,
                        voice=voice,
                        language=self.session.language.value,
                        priority=Priority.LIVE,
                    )
                )

    async def _play_ack(self) -> None:
        if not self._ack:
            return
        clip = self._ack[self._ack_index % len(self._ack)]
        self._ack_index += 1
        await self.transport.send_json(
            {
                "type": "audio_start",
                "utterance_id": "ack",
                "sentence_index": 0,
                "sample_rate": clip.sample_rate,
                "bytes": len(clip.pcm16),
                "text": "",
            }
        )
        await self.transport.send_bytes(clip.pcm16)
        await self.transport.send_json(
            {"type": "audio_end", "utterance_id": "ack", "sentence_index": 0}
        )

    async def _switch_to_text(self, why: str) -> None:
        """EC-M-01 / EC-S-07: the recruiter must know an interview was not spoken."""
        if not self.voice_mode:
            return
        self.voice_mode = False
        self._voice = None
        async with self.deps.sessionmaker() as db:
            session = await db.get(InterviewSession, self.session_id)
            assert session is not None
            session.effective_mode = InterviewMode.text
            await sessions.add_turn(
                db,
                session,
                TurnSpeaker.system,
                f"switched to text ({why})",
                started_ms=sessions.offset_ms(session),
                flags={"mode_switch": True},
            )
            await db.commit()
        await self.transport.send_json(
            {"type": "notice", "code": "mode_switched", "message": "continuing in text"}
        )

    async def _system_note(self, code: str) -> None:
        async with self.deps.sessionmaker() as db:
            session = await db.get(InterviewSession, self.session_id)
            assert session is not None
            await sessions.add_turn(
                db,
                session,
                TurnSpeaker.system,
                code,
                started_ms=sessions.offset_ms(session),
                flags={code: True},
            )
            await db.commit()

    async def _finish(self, reason: SessionEndReason) -> None:
        if self.ended:
            return
        self.ended = True
        async with self.deps.sessionmaker() as db:
            await sessions.end_session(
                db, self.deps.redis, self.deps.queue, self.session_id, reason=reason
            )
        await self.transport.send_json({"type": "ended", "reason": reason.value})
        await self.transport.close(1000, "interview ended")

    async def _heartbeat_loop(self) -> None:
        settings = self.deps.settings
        while True:
            await asyncio.sleep(settings.session_lock_renew_sec)
            alive = await sessions.heartbeat(
                self.deps.sessionmaker, self.deps.redis, settings, self.session_id, self.owner
            )
            if not alive:
                await self.transport.close(4409, "this interview was opened elsewhere")
                return

    async def _silence_loop(self) -> None:
        """EC-B-01: a question that gets no answer at all is not waited on forever.
        The clock starts when the question has finished playing and is reset
        by any speech or typing. Past `silence_nudge_sec` the graph gets a
        `silence` turn: the first one is a gentle nudge, the second rephrases
        the question, after that the criterion is given up as not_assessed
        (handle_silence). Nothing fires while the interviewer is speaking, the
        candidate is talking, or an answer is still being processed."""
        settings = self.deps.settings
        while not self.ended:
            await asyncio.sleep(1.0)
            if not self.voice_mode or self.ended:
                continue
            busy = (
                self._current is not None  # a question or reply is still playing
                or self._speaking
                or self._awaiting_reply  # an answer is between STT and the reply
                or self._merge_into is not None  # half an answer is waiting for the rest
                or self._turn_lock.locked()
            )
            if busy:
                continue
            quiet_since = max(self._question_at, self._last_heard)
            if time.monotonic() - quiet_since < settings.silence_nudge_sec:
                continue
            self._last_heard = time.monotonic()  # one silence turn per window
            self._spawn(self._submit(None, "silence"))

    async def _control_loop(self) -> None:
        pubsub = self.deps.redis.pubsub()
        await pubsub.subscribe(capacity.control_channel(self.session_id))
        try:
            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                if json.loads(message["data"]).get("action") == "abort":
                    self.ended = True
                    await self.transport.send_json(
                        {
                            "type": "ended",
                            "reason": "aborted_by_recruiter",
                            "message": "The hiring team has ended this interview.",
                        }
                    )
                    await self.transport.close(1000, "interview ended by the hiring team")
                    return
        finally:
            with contextlib.suppress(Exception):
                await pubsub.unsubscribe()
                await pubsub.aclose()  # type: ignore[no-untyped-call]


SendJson = Callable[[dict[str, Any]], Awaitable[None]]
_ = pcm_duration_ms  # re-exported for the voice tests
