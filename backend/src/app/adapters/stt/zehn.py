"""zehn-whisper: multipart upload, verbose_json with word timings."""

from __future__ import annotations

from app.adapters.gateway.client import GatewayClient
from app.adapters.gateway.limiter import Priority
from app.adapters.stt.base import Transcript, Word


class ZehnSTT:
    def __init__(self, client: GatewayClient, *, model: str) -> None:
        self._client = client
        self._model = model

    async def transcribe(
        self,
        wav: bytes,
        *,
        language: str,
        prompt: str | None,
        priority: Priority,
    ) -> Transcript:
        # A dict with a list value is how httpx repeats a multipart field
        # (`timestamp_granularities[]` once per granularity, provider guide);
        # a list of tuples would be sent as a raw body instead.
        data: dict[str, str | list[str]] = {
            "model": self._model,
            "language": language,
            "response_format": "verbose_json",
            "timestamp_granularities[]": ["word", "segment"],
        }
        if prompt:
            # Job vocabulary + the previous chunk's last sentence. Measured:
            # without it "PostgreSQL" came back as "pastkraskiy" (stack.md §6).
            # Never recruiter notes or other candidates' data.
            data["prompt"] = prompt[:800]
        response = await self._client.request(
            "POST",
            "audio/transcriptions",
            pool="stt",
            priority=priority,
            data=data,
            files={"file": ("chunk.wav", wav, "audio/wav")},
            max_retries=1,  # EC-S-11: one retry with the same bytes, then a marked gap
        )
        payload = response.json()
        words = [
            Word(
                text=str(item.get("word", "")).strip(),
                start_ms=round(float(item.get("start", 0)) * 1000),
                end_ms=round(float(item.get("end", 0)) * 1000),
                probability=float(item.get("probability", 0.0)),
            )
            for item in payload.get("words") or []
            if str(item.get("word", "")).strip()
        ]
        usage = payload.get("usage") or {}
        return Transcript(
            text=str(payload.get("text", "")).strip(),
            words=words,
            billed_seconds=int(usage.get("seconds") or 0),
            model_label=f"zehnmind:{self._model}",
        )
