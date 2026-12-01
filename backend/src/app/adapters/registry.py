"""Builds every adapter from settings, once per process.

The API lifespan and the worker startup both call `build_providers`; tests
build a `Providers` by hand with fakes. Nothing else constructs an adapter,
so "which implementation is live" is answered by reading this one file.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from redis.asyncio import Redis

from app.adapters.embeddings.base import Embeddings
from app.adapters.embeddings.fake import FakeEmbeddings
from app.adapters.embeddings.zehn import ZehnEmbeddings
from app.adapters.gateway.client import GatewayClient
from app.adapters.gateway.limiter import NullLimiter, RedisSlotLimiter, SlotLimiter
from app.adapters.llm.base import LLM
from app.adapters.llm.fake import FakeLLM
from app.adapters.llm.zehn import ZehnLLM
from app.adapters.reranker.base import Reranker
from app.adapters.reranker.fake import FakeReranker
from app.adapters.reranker.zehn import ZehnReranker
from app.adapters.storage.base import ObjectStorage
from app.adapters.storage.local import LocalStorage
from app.adapters.storage.minio import MinioStorage
from app.adapters.stt.base import STT
from app.adapters.stt.fake import FakeSTT
from app.adapters.stt.zehn import ZehnSTT
from app.adapters.tts.base import TTS
from app.adapters.tts.fake import FakeTTS
from app.adapters.tts.zehn import ZehnTTS
from app.adapters.vad.base import VadModel
from app.adapters.vad.energy import EnergyFactory
from app.config import Settings


@dataclass
class Providers:
    llm: LLM
    stt: STT
    tts: TTS
    embeddings: Embeddings
    reranker: Reranker
    storage: ObjectStorage
    vad_factory: Callable[[], VadModel]
    limiter: SlotLimiter = field(default_factory=NullLimiter)
    gateway: GatewayClient | None = None

    async def gateway_healthy(self) -> bool:
        # With every provider faked there is no gateway to be unhealthy.
        return True if self.gateway is None else await self.gateway.healthy()

    async def aclose(self) -> None:
        if self.gateway is not None:
            await self.gateway.aclose()


def build_storage(settings: Settings) -> ObjectStorage:
    if settings.storage_backend == "local":
        return LocalStorage(settings.local_storage_dir)
    return MinioStorage(
        endpoint=settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key.get_secret_value(),
        secure=settings.minio_secure,
        public_endpoint=settings.minio_public_endpoint,
    )


def build_providers(settings: Settings, redis: Redis, *, with_vad: bool = True) -> Providers:
    """`with_vad=False` for the worker: it holds no model at all (ADR-0013)."""
    limiter = RedisSlotLimiter(
        redis,
        limits={
            "stt": settings.gateway_slots_stt,
            "tts": settings.gateway_slots_tts,
            "llm": settings.gateway_slots_llm,
        },
        worker_slots_while_live=settings.worker_llm_slots_while_live,
        wait_timeout_sec=settings.gateway_wait_timeout_sec,
    )
    gateway: GatewayClient | None = None
    if settings.zehn_api_key is not None:
        gateway = GatewayClient(
            base_url=settings.zehn_base_url,
            api_key=settings.zehn_api_key,
            timeout_sec=settings.zehn_timeout_sec,
            limiter=limiter,
        )

    def need_gateway() -> GatewayClient:
        if gateway is None:  # config validation already refuses this combination
            raise RuntimeError("a zehn provider is configured without ZEHN_API_KEY")
        return gateway

    llm: LLM = (
        ZehnLLM(need_gateway(), model=settings.llm_model)
        if settings.llm_provider == "zehn"
        else FakeLLM()
    )
    stt: STT = (
        ZehnSTT(need_gateway(), model=settings.stt_model)
        if settings.stt_provider == "zehn"
        else FakeSTT()
    )
    tts: TTS = (
        ZehnTTS(
            need_gateway(),
            model=settings.tts_model,
            num_step=settings.tts_num_step,
            sample_rate=settings.sample_rate,
        )
        if settings.tts_provider == "zehn"
        else FakeTTS()
    )
    embeddings: Embeddings = (
        ZehnEmbeddings(need_gateway(), model=settings.embedding_model)
        if settings.embeddings_provider == "zehn"
        else FakeEmbeddings()
    )
    reranker: Reranker = (
        ZehnReranker(need_gateway(), model=settings.rerank_model)
        if settings.reranker_provider == "zehn"
        else FakeReranker()
    )
    vad_factory: Callable[[], VadModel]
    if with_vad and settings.vad_provider == "silero":
        from app.adapters.vad.silero import SileroFactory  # onnxruntime only where needed

        vad_factory = SileroFactory(settings.silero_model_path)
    else:
        vad_factory = EnergyFactory()

    return Providers(
        llm=llm,
        stt=stt,
        tts=tts,
        embeddings=embeddings,
        reranker=reranker,
        storage=build_storage(settings),
        vad_factory=vad_factory,
        limiter=limiter,
        gateway=gateway,
    )
