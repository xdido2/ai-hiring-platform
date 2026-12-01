"""S11 end to end on fakes: PCM frames -> VAD -> pause-chunked STT -> graph ->
sentence TTS -> audio frames; barge-in; recording finalize.

Synthetic audio: "speech" is a loud tone (the energy VAD calls it speech),
silence is zeros. FakeSTT returns a scripted text per uploaded chunk, so the
timing arithmetic is real even though nothing is recognized.
"""

from __future__ import annotations

import time
from typing import Any

import numpy as np

from app.adapters.stt.fake import FakeSTT
from tests.conftest import make_settings
from tests.e2e.conftest import Stack, open_stack

FRAME_SAMPLES = 320  # 20 ms at 16 kHz, what a browser AudioWorklet would send


def tone(ms: int, amplitude: float = 0.3) -> bytes:
    t = np.arange(int(16 * ms)) / 16_000
    return (amplitude * np.sin(2 * np.pi * 180 * t) * 32767).astype("<i2").tobytes()


def silence(ms: int) -> bytes:
    return b"\x00\x00" * int(16 * ms)


def send_audio(ws: Any, pcm: bytes) -> None:
    for start in range(0, len(pcm), FRAME_SAMPLES * 2):
        ws.send_bytes(pcm[start : start + FRAME_SAMPLES * 2])


def read_until(ws: Any, predicate: Any, limit: int = 400) -> list[Any]:
    seen: list[Any] = []
    for _ in range(limit):
        message = ws.receive()
        if message.get("bytes") is not None:
            seen.append(("audio", len(message["bytes"])))
            continue
        import json

        data = json.loads(message["text"])
        seen.append(data)
        if predicate(data):
            return seen
    raise AssertionError(
        f"predicate never matched: {[m if isinstance(m, tuple) else m['type'] for m in seen]}"
    )


def is_type(kind: str) -> Any:
    return lambda m: m.get("type") == kind


def test_voice_interview_with_barge_in_and_recording(stack: Stack) -> None:
    stt = FakeSTT()
    stt.script(
        "I am a backend developer with five years of Python experience.",
        "I ran PostgreSQL schema migrations with Alembic in production and tested the rollback.",
        "I built FastAPI services on the asyncio event loop.",
    )
    stack.providers.stt = stt
    recruiter = stack.seed_staff()
    job = stack.open_job(recruiter, interview_mode="voice", max_turns=2)
    application_id, invite = stack.apply_and_invite(recruiter, job["id"])
    started = stack.start(invite, mode="voice")
    assert started["mode"] == "voice"

    ws = stack.connect(started["session_token"])
    ready = ws.receive_json()
    assert ready["mode"] == "voice"
    ws.send_json({"type": "start", "sample_rate": 16_000})
    greeting = read_until(ws, is_type("utterance_end"))
    assert any(m == ("audio", m[1]) for m in greeting if isinstance(m, tuple)), (
        "the greeting is spoken"
    )
    audio_starts = [m for m in greeting if isinstance(m, dict) and m["type"] == "audio_start"]
    assert len(audio_starts) >= 2, "sentence-level TTS: one synthesis per sentence (ADR-0012)"
    greeting_id = audio_starts[0]["utterance_id"]
    ws.send_json({"type": "playback", "utterance_id": greeting_id, "event": "ended"})

    # Answer 1: 3 s of speech, then silence past the end-of-turn window.
    send_audio(ws, tone(3000) + silence(900))
    answer = read_until(ws, is_type("turn_committed"))
    assert any(isinstance(m, dict) and m["type"] == "listening" for m in answer)
    committed = answer[-1]
    assert committed["text"].startswith("I am a backend developer")

    # The next question starts playing; the candidate talks over it.
    question = read_until(ws, is_type("audio_start"))
    utterance_id = question[-1]["utterance_id"]
    ws.send_json(
        {"type": "playback", "utterance_id": utterance_id, "event": "progress", "played_ms": 1200}
    )
    time.sleep(0.2)
    send_audio(ws, tone(400))  # barge-in (EC-B-04)
    cancelled = read_until(ws, is_type("playback_cancelled"))
    assert cancelled[-1]["utterance_id"] == utterance_id
    send_audio(ws, tone(2600) + silence(900))  # the answer continues
    read_until(ws, is_type("turn_committed"))
    read_until(ws, is_type("ended"))
    stack.disconnect(ws)

    session = stack.client.get(
        f"/api/v1/applications/{application_id}/sessions", headers=recruiter
    ).json()[0]
    assert session["effective_mode"] == "voice" and session["stt_billed_seconds"] > 0
    turns = stack.client.get(
        f"/api/v1/sessions/{session['id']}/transcript", headers=recruiter
    ).json()
    interrupted = [t for t in turns if t["was_interrupted"]]
    assert interrupted, "the interrupted question is stored as truncated"
    cut = interrupted[0]
    assert cut["truncated_at_ms"] is not None and cut["truncated_at_ms"] >= cut["started_ms"]
    candidate_turns = [t for t in turns if t["speaker"] == "candidate"]
    assert all(t["words"] and t["stt_model"] == "fake:stt" for t in candidate_turns)
    first_word = candidate_turns[0]["words"][0]
    assert (
        first_word["s"] >= candidate_turns[0]["started_ms"] - 200
    )  # word timings are session offsets
    assert any(
        t["llm_ttft_ms"] is not None and t["tts_first_sentence_ms"] is not None for t in turns
    )

    stack.drain()  # finalize the recording and grade
    refreshed = stack.client.get(
        f"/api/v1/applications/{application_id}/sessions", headers=recruiter
    ).json()[0]
    assert refreshed["recording_status"] == "ready"  # FR-D-08
    recording = stack.client.get(f"/api/v1/sessions/{session['id']}/recording", headers=recruiter)
    assert (
        recording.status_code == 200
        and recording.json()["expires_in"] == stack.settings.presign_ttl_sec
    )
    audit = stack.client.get(
        "/api/v1/audit",
        params={"entity_type": "session", "entity_id": session["id"]},
        headers=recruiter,
    )
    assert audit.status_code == 404 or any(
        a["action"] == "recording.accessed" for a in audit.json()
    )


def test_mic_lost_switches_to_text(stack: Stack) -> None:
    # EC-M-01: the interview continues by typing, and the recruiter can see it was not spoken.
    recruiter = stack.seed_staff()
    job = stack.open_job(recruiter, interview_mode="voice", max_turns=3)
    application_id, invite = stack.apply_and_invite(recruiter, job["id"])
    ws = stack.connect(stack.start(invite, mode="voice")["session_token"])
    ws.receive_json()
    read_until(ws, is_type("utterance_end"))
    ws.send_json({"type": "control", "action": "switch_to_text"})
    notice = read_until(ws, is_type("notice"))[-1]
    assert notice["code"] == "mode_switched"
    ws.send_json(
        {
            "type": "text_answer",
            "text": "I am a backend developer with five years of Python experience.",
        }
    )
    read_until(ws, is_type("utterance_end"))
    stack.disconnect(ws)
    session = stack.client.get(
        f"/api/v1/applications/{application_id}/sessions", headers=recruiter
    ).json()[0]
    assert session["mode"] == "voice" and session["effective_mode"] == "text"


def test_pause_mid_answer_is_one_answer_not_a_barge_in(stack: Stack) -> None:
    """The VAD takes a long pause for the end of the turn and the reply starts;
    the candidate keeps talking before a single sound of the reply is played.
    Found by the live voice simulation: the gateway's TTS pauses between
    sentences for longer than end_of_turn_ms. Expected: the reply is dropped,
    the graph forks from the checkpoint before it, and both parts become one
    candidate turn."""
    from app.adapters.tts.fake import FakeTTS

    stt = FakeSTT()
    stt.script(
        "I am a backend developer with five years of Python experience.",
        "I ran PostgreSQL schema migrations with Alembic in production",
        "and I always tested the rollback on a copy of production first.",
    )
    stack.providers.stt = stt
    recruiter = stack.seed_staff()
    job = stack.open_job(recruiter, interview_mode="voice", max_turns=3)
    application_id, invite = stack.apply_and_invite(recruiter, job["id"])
    stack.providers.tts = FakeTTS(delay_sec=0.6)  # replies take a moment to synthesize
    ws = stack.connect(stack.start(invite, mode="voice")["session_token"])
    ws.receive_json()
    first = read_until(ws, is_type("speech_end"))
    ws.send_json({"type": "playback", "utterance_id": first[-1]["utterance_id"], "event": "ended"})
    send_audio(ws, tone(2500) + silence(900))  # the intro answer
    read_until(ws, is_type("turn_committed"))
    question = read_until(ws, is_type("speech_end"))[-1]
    ws.send_json({"type": "playback", "utterance_id": question["utterance_id"], "event": "ended"})

    send_audio(ws, tone(2500) + silence(700))  # part one, then a pause the VAD calls the end
    read_until(ws, is_type("turn_committed"))
    send_audio(ws, tone(2500) + silence(900))  # ...but the answer goes on
    committed = read_until(ws, is_type("turn_committed"))[-1]
    assert committed["text"].endswith("copy of production first."), committed
    read_until(ws, is_type("speech_end"))
    stack.disconnect(ws)

    session = stack.client.get(
        f"/api/v1/applications/{application_id}/sessions", headers=recruiter
    ).json()[0]
    turns = stack.client.get(
        f"/api/v1/sessions/{session['id']}/transcript", headers=recruiter
    ).json()
    candidates = [t for t in turns if t["speaker"] == "candidate"]
    assert len(candidates) == 2, [t["text"] for t in candidates]
    merged = candidates[1]
    assert (
        merged["flags"].get("continued")
        and "Alembic" in merged["text"]
        and "rollback" in merged["text"]
    )
    interviewer = [t for t in turns if t["speaker"] == "interviewer"]
    assert all(t["text"] and not t["was_interrupted"] for t in interviewer), (
        "no empty or cut questions"
    )
    # Audio is sent faster than real time here, so only the stream's own
    # guarantee is checked: candidate offsets never go negative or backwards.
    offsets = [t["started_ms"] for t in candidates]
    assert offsets == sorted(offsets) and offsets[0] >= 0


def test_silence_after_a_question_is_nudged_then_rephrased_then_left() -> None:
    """EC-B-01: the candidate says nothing at all. The server's silence clock,
    started when the question finished playing, hands the graph a `silence`
    turn: first a nudge, then the question rephrased, then the interview moves
    on instead of waiting forever."""
    with open_stack(make_settings(silence_nudge_sec=1)) as stack:
        recruiter = stack.seed_staff()
        job = stack.open_job(recruiter, interview_mode="voice", max_turns=4)
        _, invite = stack.apply_and_invite(recruiter, job["id"])
        ws = stack.connect(stack.start(invite, mode="voice")["session_token"])
        ws.receive_json()

        def finish_playing() -> dict[str, Any]:
            start = read_until(ws, is_type("utterance_start"))[-1]
            end = read_until(ws, is_type("speech_end"))[-1]
            ws.send_json(
                {"type": "playback", "utterance_id": end["utterance_id"], "event": "ended"}
            )
            return start

        assert finish_playing()["kind"] == "greet"
        started = time.monotonic()
        assert finish_playing()["kind"] == "nudge"  # silence 1: "take your time"
        assert time.monotonic() - started >= 1.0, "never before silence_nudge_sec"
        assert finish_playing()["kind"] == "rephrase"  # silence 2: the question, simpler
        moved_on = finish_playing()["kind"]  # silence 3: given up, the interview goes on
        assert moved_on not in ("nudge", "rephrase"), moved_on
        stack.disconnect(ws)


def test_talking_resets_the_silence_clock() -> None:
    """Speech is a sign of life even before the answer is over: no nudge while
    the candidate is talking or right after."""
    stt = FakeSTT()
    stt.script("I am a backend developer with five years of Python experience.")
    with open_stack(make_settings(silence_nudge_sec=2)) as stack:
        stack.providers.stt = stt
        recruiter = stack.seed_staff()
        job = stack.open_job(recruiter, interview_mode="voice", max_turns=3)
        _, invite = stack.apply_and_invite(recruiter, job["id"])
        ws = stack.connect(stack.start(invite, mode="voice")["session_token"])
        ws.receive_json()
        greeting = read_until(ws, is_type("speech_end"))[-1]
        ws.send_json(
            {"type": "playback", "utterance_id": greeting["utterance_id"], "event": "ended"}
        )
        send_audio(ws, tone(1500))  # talking...
        time.sleep(2.5)  # ...past silence_nudge_sec, but the turn is not over yet
        send_audio(ws, tone(500) + silence(900))
        seen = read_until(ws, is_type("utterance_start"))
        kinds = [
            m["kind"] for m in seen if isinstance(m, dict) and m.get("type") == "utterance_start"
        ]
        assert "nudge" not in kinds and any(
            isinstance(m, dict) and m.get("type") == "turn_committed" for m in seen
        ), seen
        stack.disconnect(ws)
