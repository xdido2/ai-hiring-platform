"""Interview WebSocket protocol, version 1. Message envelopes only.

Text frames are JSON objects with `type` (and optional `v`, default 1).
Binary frames are audio: client -> server is PCM16 little-endian mono at the
sample rate declared in `start` (16 kHz recommended; the server resamples
anything else, EC-M-05); server -> client is PCM16 16 kHz, each sentence
announced by an `audio_start` frame and closed by `audio_end`.
(Deviation #15: PCM rather than Opus from the browser.)

Client -> server
  auth            {token}                       first frame, within 5 s; the session JWT, never the invite
  start           {sample_rate?}                ready to begin or resume
  text_answer     {text}                        a typed answer (text mode, or any time as fallback)
  control         {action: repeat|stop|switch_to_text}
  playback        {utterance_id, event: started|progress|ended, played_ms?}
  ping            {}
Server -> client
  ready           {session_id, mode, language, phase, resumed, transcript[], remaining{turns, seconds}}
  utterance_start {utterance_id, kind}
  interviewer_text{utterance_id, delta}         captions / the text-mode message, streamed
  audio_start     {utterance_id, sentence_index, sample_rate, bytes, text}  then one binary frame
  audio_end       {utterance_id, sentence_index}
  utterance_end   {utterance_id}               the text is complete
  speech_end      {utterance_id, duration_ms}  all audio of the utterance has been sent
  listening       {}                            VAD heard speech
  turn_committed  {turn_index, text}            the candidate turn as stored
  playback_cancelled {utterance_id}             barge-in: clear the playback queue now
  notice          {code, message}               tts_degraded | mode_switched | ...
  ended           {reason, message?}
  error           {code, message}
  pong            {}
Close codes: 4400 protocol error, 4401 not authenticated, 4403 credential
refused, 4409 already open elsewhere, 4410 session closed.

4409 after a refresh is expected for a moment: the new socket can arrive
before the server has processed the old one's close. A client retries 4409
a few times over ~2 s before telling the candidate another tab is open; the
lock expires on its own after 30 s if the old process died (EC-N-03, EC-N-09).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

PROTOCOL_VERSION = 1

CLOSE_PROTOCOL = 4400
CLOSE_UNAUTHENTICATED = 4401
CLOSE_FORBIDDEN = 4403
CLOSE_ALREADY_OPEN = 4409
CLOSE_SESSION_CLOSED = 4410


class _Message(BaseModel):
    model_config = ConfigDict(extra="ignore")
    v: int = PROTOCOL_VERSION


class Auth(_Message):
    type: Literal["auth"]
    token: str = Field(max_length=4096)


class Start(_Message):
    type: Literal["start"]
    sample_rate: int = Field(default=16_000, ge=8_000, le=48_000)


class TextAnswer(_Message):
    type: Literal["text_answer"]
    text: str = Field(max_length=4000)


class Control(_Message):
    type: Literal["control"]
    action: Literal["repeat", "stop", "switch_to_text"]


class Playback(_Message):
    type: Literal["playback"]
    utterance_id: str = Field(max_length=80)
    event: Literal["started", "progress", "ended"]
    played_ms: int | None = Field(default=None, ge=0)


class Ping(_Message):
    type: Literal["ping"]


ClientMessage = Annotated[
    Auth | Start | TextAnswer | Control | Playback | Ping, Field(discriminator="type")
]
client_message = TypeAdapter(ClientMessage)
