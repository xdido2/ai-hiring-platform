"""VoiceInput keeps the whole answer's audio, however the frames keep coming.

Regression: the browser streams frames continuously, silence included. The
turn's audio used to be cut from the rolling buffer in finish(), which runs
in its own task; by then the next frame had trimmed the buffer to the
pre-roll, and a long answer was stored as its last half second.
"""

from __future__ import annotations

import numpy as np

from app.adapters.stt.fake import FakeSTT
from app.adapters.vad.energy import EnergyFactory
from app.domain.interview.chunking import TurnEnded
from app.services.voice_pipeline import VoiceInput
from tests.conftest import make_settings

FRAME = 320 * 2  # 20 ms of 16 kHz PCM16


def tone(ms: int) -> bytes:
    t = np.arange(16 * ms) / 16_000
    return (0.3 * np.sin(2 * np.pi * 180 * t) * 32767).astype("<i2").tobytes()


def silence(ms: int) -> bytes:
    return b"\x00\x00" * (16 * ms)


def feed(voice: VoiceInput, pcm: bytes) -> list[object]:
    events: list[object] = []
    for start in range(0, len(pcm), FRAME):
        events.extend(voice.feed(pcm[start : start + FRAME]))
    return events


async def test_long_answer_keeps_all_of_its_audio_while_frames_keep_coming() -> None:
    stt = FakeSTT()
    stt.script("first part", "second part", "third part")
    voice = VoiceInput(
        vad_model=EnergyFactory()(),
        stt=stt,
        settings=make_settings(),
        language="uz",
        vocabulary="",
        clock=lambda: 0,
    )
    # 9 s of speech with short breaths (several pause-chunks), then the end of the turn.
    speech = tone(3000) + silence(300) + tone(3000) + silence(300) + tone(3000)
    events = feed(voice, speech + silence(700))
    ended = [e for e in events if isinstance(e, TurnEnded)]
    assert len(ended) == 1

    feed(voice, silence(2000))  # the browser goes on streaming before finish() runs

    utterance = await voice.finish(ended[0])
    seconds = len(utterance.pcm) / 32_000
    assert seconds >= 9.0, f"stored {seconds:.1f} s of a 9.6 s answer"
    assert "third part" in utterance.text
