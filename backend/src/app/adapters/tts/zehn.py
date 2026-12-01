"""omnivoice: one sentence per call, WAV back, resampled to 16 kHz here.

WAV rather than raw `pcm`: the guide does not document PCM bit depth or
sample rate, and a WAV header states both. Reading the rate from the header
instead of assuming 24 kHz means a provider-side change cannot silently pitch-
shift the interviewer.
"""

from __future__ import annotations

from app.adapters.gateway.client import GatewayClient
from app.adapters.gateway.limiter import Priority
from app.adapters.tts.base import Speech
from app.domain.audio import decode_wav, resample_pcm16


class ZehnTTS:
    def __init__(
        self, client: GatewayClient, *, model: str, num_step: int, sample_rate: int
    ) -> None:
        self._client = client
        self._model = model
        self._num_step = num_step
        self._sample_rate = sample_rate

    async def synthesize(
        self,
        text: str,
        *,
        voice: str,
        language: str,
        priority: Priority,
    ) -> Speech:
        response = await self._client.request(
            "POST",
            "audio/speech",
            pool="tts",
            priority=priority,
            json_body={
                "model": self._model,
                "input": text[:4096],
                "voice": voice,
                "language": language,
                "response_format": "wav",
                "num_step": self._num_step,
            },
            max_retries=1,  # EC-S-07: retry the sentence once, then degrade to text
        )
        pcm, rate, channels = decode_wav(response.content)
        pcm = resample_pcm16(pcm, rate, self._sample_rate, channels=channels)
        return Speech(pcm16=pcm, sample_rate=self._sample_rate, characters=len(text))
