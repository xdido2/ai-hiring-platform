# Two targets from one build: the API (holds Silero VAD, no ffmpeg) and the
# worker (ffmpeg for the recording mix, no model at all, ADR-0013).
# python:3.13 because onnxruntime has no cp314 wheel for macOS arm64 yet,
# and the host-side dev venv should match the image.
FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_CACHE=1
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY migrations ./migrations
COPY alembic.ini ./
RUN uv sync --frozen --no-dev
ENV PATH="/app/.venv/bin:$PATH" PYTHONPATH=/app/src
RUN useradd --uid 10001 --create-home app && chown -R app /app
USER app

FROM base AS api
# The one model in the system, pinned by release tag.
ADD --chown=app https://github.com/snakers4/silero-vad/raw/v5.1.2/src/silero_vad/data/silero_vad.onnx /app/models/silero_vad.onnx
EXPOSE 8000

FROM base AS worker
# A static ffmpeg (~80 MB) instead of Debian's package, which pulls ~1.9 GB of
# libraries into the image: on an 8 GB machine image size is disk and memory.
COPY --from=mwader/static-ffmpeg:7.1 /ffmpeg /usr/local/bin/ffmpeg
