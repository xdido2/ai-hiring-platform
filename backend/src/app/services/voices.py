"""Interviewer voices: the fixed list and short audible samples.

The list is omnivoice's 22 built-in Uzbek speakers, as the gateway's
`GET /v1/audio/voices` returned them on 2026-12-01. It is a constant rather
than a live catalogue call: the job form only needs ids, and an unknown id
must never reach the provider.

A sample is a fixed sentence per interview language, never caller text, so
the preview cannot be used as a free TTS endpoint. Each (voice, language)
pair is synthesized once per API process and then served from memory: a
recruiter browsing voices costs at most one TTS call per pair, at assistant
priority (never ahead of a live interview).
"""

from __future__ import annotations

from app.adapters.gateway.client import GatewayError
from app.adapters.gateway.limiter import Priority
from app.adapters.registry import Providers
from app.domain.audio import encode_wav
from app.domain.enums import InterviewLanguage
from app.errors import NotFound, ServiceUnavailable

VOICES = frozenset({
    "akmal", "aziza", "bekzod", "bobur", "dilnoza", "doniyor", "farrux", "gulnora",
    "jasur", "javlon", "kamola", "madina", "malika", "nigora", "nodira", "otabek",
    "rustam", "sardor", "sevara", "shahnoza", "sherzod", "zarina",
})  # fmt: skip

PREVIEW_TEXT: dict[InterviewLanguage, str] = {
    InterviewLanguage.uz: "Assalomu alaykum! Men sizning suhbatdoshingizman. Keling, tajribangiz haqida gaplashamiz.",
    InterviewLanguage.ru: "Здравствуйте! Я ваш интервьюер. Давайте поговорим о вашем опыте.",
    InterviewLanguage.en: "Hello! I am your interviewer. Let us talk about your experience.",
}

PreviewCache = dict[tuple[str, str], bytes]


async def preview(
    providers: Providers, cache: PreviewCache, voice_id: str, language: InterviewLanguage
) -> bytes:
    """WAV bytes of the sample, from the cache when this pair was heard before."""
    if voice_id not in VOICES:
        raise NotFound("voice not found")
    key = (voice_id, language.value)
    if key in cache:
        return cache[key]
    try:
        speech = await providers.tts.synthesize(
            PREVIEW_TEXT[language],
            voice=voice_id,
            language=language.value,
            priority=Priority.ASSISTANT,
        )
    except GatewayError:
        raise ServiceUnavailable(
            "the voice sample is unavailable right now", code="provider_unavailable"
        ) from None
    wav = encode_wav(speech.pcm16, speech.sample_rate)
    cache[key] = wav
    return wav
