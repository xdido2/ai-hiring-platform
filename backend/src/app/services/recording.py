"""Finalize the session recording from the per-turn segments (FR-D-08).

Each turn's audio is stored as its own labelled segment while the interview
runs (which is what makes diarization unnecessary). After the session ends,
the worker places every segment on one timeline at its `started_ms`, so the
mix keeps the same clock as the transcript and an evidence quote's start_ms
is a valid seek target in the mix (FR-D-09, EC-D-03).

Idempotent (EC-N-10): a redelivered job overwrites the same object key.
Failure is visible (EC-D-02): `failed`, segments kept, retryable.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters.storage.base import ObjectStorage
from app.config import Settings
from app.db.models import InterviewSession, InterviewTurn
from app.domain.audio import decode_wav, encode_wav, mix_timeline, pcm_duration_ms, resample_pcm16
from app.domain.enums import RecordingStatus

log = logging.getLogger("app.recording")


async def _encode_ogg(wav: bytes) -> bytes | None:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        return None
    process = await asyncio.create_subprocess_exec(
        ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "wav", "-i", "pipe:0",
        "-c:a", "libopus", "-b:a", "32k", "-f", "ogg", "pipe:1",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )  # fmt: skip
    out, _ = await process.communicate(wav)
    return out if process.returncode == 0 and out else None


async def finalize_recording(
    sessionmaker: async_sessionmaker[AsyncSession],
    storage: ObjectStorage,
    settings: Settings,
    session_id: uuid.UUID,
) -> RecordingStatus:
    async with sessionmaker() as db:
        session = await db.get(InterviewSession, session_id, with_for_update=True)
        if session is None:
            return RecordingStatus.failed
        if session.recording_status is RecordingStatus.ready:
            return RecordingStatus.ready
        turns = (
            (
                await db.execute(
                    select(InterviewTurn)
                    .where(
                        InterviewTurn.session_id == session_id,
                        InterviewTurn.audio_object_key.is_not(None),
                    )
                    .order_by(InterviewTurn.started_ms)
                )
            )
            .scalars()
            .all()
        )
        if not turns:
            # A text interview has nothing to mix; that is not a failure.
            return session.recording_status
        session.recording_status = RecordingStatus.finalizing
        await db.commit()
        try:
            segments: list[tuple[int, bytes]] = []
            for turn in turns:
                assert turn.audio_object_key is not None
                pcm, rate, channels = decode_wav(
                    await storage.get(settings.bucket_audio, turn.audio_object_key)
                )
                segments.append(
                    (
                        turn.started_ms,
                        resample_pcm16(pcm, rate, settings.sample_rate, channels=channels),
                    )
                )
            mixed = mix_timeline(segments, settings.sample_rate)
            wav = encode_wav(mixed, settings.sample_rate)
            encoded = await _encode_ogg(wav)
            key = f"recordings/{session_id}.{'ogg' if encoded else 'wav'}"
            await storage.put(
                settings.bucket_audio, key, encoded or wav, "audio/ogg" if encoded else "audio/wav"
            )
            session.recording_object_key = key
            session.recording_duration_ms = pcm_duration_ms(mixed, settings.sample_rate)
            session.recording_status = RecordingStatus.ready
        except Exception as error:
            log.warning(
                "recording finalize failed",
                extra={"session_id": str(session_id), "error": type(error).__name__},
            )
            session.recording_status = RecordingStatus.failed
        await db.commit()
        return session.recording_status
