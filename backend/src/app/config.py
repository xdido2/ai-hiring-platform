"""Application settings: the only module that reads the environment.

code-layout.md rule 5: every address, port, bucket and model id comes from
here. No `localhost` is typed anywhere else in `src/`, which is what keeps the
topology a deployment parameter and a vendor's model rename a config change.

Grouped by the slice that introduced each field (build-order.md), so the
file reads in the same order the system was built.
"""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import BeforeValidator, Field, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Environment = Literal["local", "ci", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
AIProvider = Literal["zehn", "fake"]

ASYNC_DRIVER = "postgresql+psycopg://"


class ConfigurationError(RuntimeError):
    """Configuration is invalid. Never carries the offending value."""


def _split_csv(value: object) -> object:
    # NoDecode on the field stops pydantic-settings from JSON-decoding the raw
    # env string before this validator sees it.
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return value


CsvTuple = Annotated[tuple[str, ...], NoDecode, BeforeValidator(_split_csv)]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="forbid",  # a typo in .env fails startup instead of being ignored
        frozen=True,
    )

    # ------------------------------------------------------------ S1 skeleton
    database_url: SecretStr  # required, no default: a missing value fails at startup
    environment: Environment = "local"
    log_level: LogLevel = "INFO"
    cors_origins: CsvTuple = ()
    api_docs_enabled: bool = False
    db_pool_size: int = 10
    checkpoint_pool_size: int = 5  # the LangGraph checkpointer has its own pool (stack.md §3)

    # ------------------------------------------------------------ S2 auth
    jwt_secret: SecretStr  # required
    jwt_algorithm: Literal["HS256"] = "HS256"
    access_token_ttl_sec: int = 30 * 60
    # The candidate's session credential lives as long as the interview can:
    # max_duration + grace + this margin (FR-C-05).
    session_token_margin_sec: int = 10 * 60

    # ------------------------------------------------------------ S4 storage + queue
    redis_url: str = "redis://localhost:6379/0"
    storage_backend: Literal["minio", "local"] = "minio"
    minio_endpoint: str = "localhost:9000"
    # Host:port presigned URLs are signed for. Inside compose the API reaches
    # MinIO as `minio:9000`, but the browser needs an address it can resolve.
    minio_public_endpoint: str | None = None
    minio_access_key: str = "hiring"
    minio_secret_key: SecretStr = SecretStr("hiring-secret")
    minio_secure: bool = False
    bucket_documents: str = "documents"
    bucket_audio: str = "audio"
    local_storage_dir: str = ".storage"
    presign_ttl_sec: int = 300  # NFR-12: expiring URLs only

    cv_max_bytes: int = 10 * 1024 * 1024  # NFR-09
    reference_max_bytes: int = 25 * 1024 * 1024  # NFR-09
    default_max_body_bytes: int = 1024 * 1024
    pdf_max_pages: int = 60
    docx_max_uncompressed_bytes: int = 50 * 1024 * 1024
    parsed_text_max_chars: int = 400_000

    chunk_target_tokens: int = 400
    chunk_overlap_ratio: float = 0.15
    embedding_version: int = 1

    # ------------------------------------------------------------ gateway (ADR-0012/0013)
    zehn_base_url: str = "https://api.zehnmind.com/v1"
    zehn_api_key: SecretStr | None = None  # only the API and the worker ever see it (NFR-10)
    zehn_timeout_sec: float = 60.0
    llm_model: str = "glm-5.3-flash"
    stt_model: str = "zehn-whisper"
    tts_model: str = "omnivoice"
    embedding_model: str = "zehn-embed"
    rerank_model: str = "zehn-rerank"
    tts_default_voice: str = "sevara"
    tts_num_step: int = 16  # measured: indistinguishable from 32 at ~300 vs ~540 ms

    llm_provider: AIProvider = "zehn"
    stt_provider: AIProvider = "zehn"
    tts_provider: AIProvider = "zehn"
    embeddings_provider: AIProvider = "zehn"
    reranker_provider: AIProvider = "zehn"
    vad_provider: Literal["silero", "energy"] = "silero"
    silero_model_path: str = "models/silero_vad.onnx"

    # 4 concurrent calls per service per project, shared by every key.
    gateway_slots_stt: int = 4
    gateway_slots_tts: int = 4
    gateway_slots_llm: int = 4  # embeddings and rerank draw from this pool too
    worker_llm_slots_while_live: int = 1  # NFR-05
    gateway_wait_timeout_sec: float = 30.0
    llm_retries: int = 2

    # ------------------------------------------------------------ S5 retrieval
    retrieval_top_k: int = 20
    rrf_k: int = 60
    rerank_enabled: bool = True
    rerank_keep: int = 5
    rerank_cutoff: float = 0.30  # replaced by the eval-chosen value (NFR-16)

    # ------------------------------------------------------------ S6 intake
    invite_ttl_hours: int = 72
    apply_rate_per_ip_per_hour: int = 20  # SEC-24
    # Invitation email. Unset SMTP host: no email, the recruiter copies the link.
    public_app_url: str = "http://localhost:58080"  # base of links that leave the app
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = False
    mail_from: str = "AI Hiring Platform <no-reply@hiring.local>"
    login_rate_per_ip_per_min: int = 10  # SEC-23

    # ------------------------------------------------------------ S8 live interview
    live_session_cap: int = 2  # NFR-05
    resume_grace_sec: int = 120  # NFR-06
    idle_timeout_sec: int = 30  # SEC-09: active with no frames/heartbeat -> disconnected
    pending_session_ttl_sec: int = 600  # EC-B-12: a pending row never activated -> expired
    session_lock_ttl_sec: int = 30
    session_lock_renew_sec: int = 10
    reaper_interval_sec: int = 15
    max_followups_per_criterion: int = 1  # FR-D-04, EC-B-02
    max_cv_probes: int = 2
    max_silence_nudges: int = 2  # EC-B-01: nudge, rephrase, then move on
    answer_elapsed_cap_sec: int = 300  # one answer can never eat more than this of the time budget

    # ------------------------------------------------------------ S9 grading
    grading_temperature: Decimal = Decimal("0")
    grading_seed: int = 7
    grading_reasoning_effort: Literal["low", "high", "max"] = "high"
    grading_max_tokens: int = 4096
    default_pass_threshold: Decimal = Decimal("0.6")
    borderline_margin: Decimal = Decimal("0.05")
    fuzzy_quote_threshold: float = 90.0  # rapidfuzz 0-100
    low_confidence_threshold: float = 0.5

    # NFR-19. Prices wait on Q-16, so they default to 0. The per-session cost
    # counters run regardless, so a spend ceiling can be added later.
    price_llm_prompt_per_1k: Decimal = Decimal("0")
    price_llm_completion_per_1k: Decimal = Decimal("0")
    price_stt_per_sec: Decimal = Decimal("0")
    price_tts_per_1k_chars: Decimal = Decimal("0")

    # ------------------------------------------------------------ S11 voice
    sample_rate: int = 16_000  # internal format: 16 kHz mono PCM16 (stack.md §6)
    # NFR-03 proposed 300-800 ms. Raised after the first live interviews: at
    # 600 ms a one-second thinking pause ended the answer.
    end_of_turn_ms: int = Field(default=1200, ge=300, le=2000)
    chunk_pause_ms: int = 250  # NFR-03, ADR-0012
    min_chunk_ms: int = 2_000
    max_chunk_ms: int = 25_000
    vad_threshold: float = 0.5
    barge_in_min_speech_ms: int = 160
    silence_nudge_sec: int = 12  # EC-B-01
    stt_hard_ceiling_sec: float = 8.0  # EC-S-03
    low_stt_confidence: float = 0.6  # EC-S-02
    max_dropped_frames_per_turn: int = 50  # EC-M-06
    # ADR-0012 latency hiding: a short clip as soon as the turn ends. Off by
    # default since live use: right after a pause it sounded like the
    # interviewer cutting in, and _hold already absorbs a resumed answer silently.
    ack_enabled: bool = False
    ack_phrases: CsvTuple = ("Tushunarli.", "Yaxshi.")

    @model_validator(mode="after")
    def _validate(self) -> Self:
        if not self.database_url.get_secret_value().startswith(ASYNC_DRIVER):
            raise ValueError(f"database_url must use the {ASYNC_DRIVER} driver")
        if self.api_docs_enabled and self.environment == "production":
            raise ValueError("api_docs_enabled must be false in production")
        if len(self.jwt_secret.get_secret_value()) < 32:
            raise ValueError("jwt_secret must be at least 32 characters")
        # FAIR-10: a chunk pause longer than the end-of-turn window would
        # degenerate pause-chunking into one upload per answer.
        if self.chunk_pause_ms >= self.end_of_turn_ms:
            raise ValueError("chunk_pause_ms must be shorter than end_of_turn_ms")
        uses_gateway = "zehn" in {
            self.llm_provider,
            self.stt_provider,
            self.tts_provider,
            self.embeddings_provider,
            self.reranker_provider,
        }
        if uses_gateway and self.zehn_api_key is None:
            raise ValueError("zehn_api_key is required while any provider is 'zehn'")
        return self

    @property
    def database_url_plain(self) -> str:
        return self.database_url.get_secret_value()

    @property
    def psycopg_conninfo(self) -> str:
        """The same database for the LangGraph checkpointer's raw psycopg pool."""
        return self.database_url_plain.replace(ASYNC_DRIVER, "postgresql://", 1)


@lru_cache
def get_settings() -> Settings:
    """Read settings once per process.

    A pydantic ValidationError renders the offending input, and for
    `database_url` or `zehn_api_key` that input is a secret. It is replaced with
    a message naming the field and the reason only; `from None` keeps the
    original out of the traceback.
    """
    try:
        return Settings()  # values come from the environment
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in item['loc']) or 'settings'}: {item['msg']}"
            for item in error.errors(include_url=False, include_input=False)
        )
        raise ConfigurationError(f"invalid configuration: {problems}") from None
