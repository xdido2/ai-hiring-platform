"""One HTTP client for every Zehnmind call (ADR-0012).

Responsibilities, and only these:
- auth header from the one project key (never logged, never echoed);
- a slot from the limiter around every attempt, released during backoff;
- the provider's error contract: 429 -> honour Retry-After, 5xx/timeout ->
  1, 2, 4 s then give up, 401/403 -> GatewayAuthError (EC-S-10), other 4xx ->
  GatewayBadRequest, never retried unchanged;
- logs that carry the path, status, byte counts, duration and the gateway's
  X-Request-Id, and no content (NFR-10).

The adapters above it (llm/stt/tts/embeddings/reranker) know the payloads;
this module knows the transport.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import AsyncIterator, Mapping
from typing import Any

import httpx
from pydantic import SecretStr

from app.adapters.gateway.limiter import Pool, Priority, SlotLimiter

log = logging.getLogger("app.gateway")

_BACKOFF_SEC = (1.0, 2.0, 4.0)


class GatewayError(Exception):
    def __init__(self, message: str, *, status: int | None = None, code: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


class GatewayAuthError(GatewayError):
    """401/403: key missing, wrong, revoked or unscoped. Not retryable."""


class GatewayBadRequest(GatewayError):
    """4xx other than auth and rate limit: our request is wrong. Not retryable."""


class GatewayRateLimited(GatewayError):
    def __init__(self, message: str, *, retry_after: float) -> None:
        super().__init__(message, status=429, code="rate_limited")
        self.retry_after = retry_after


class GatewayUnavailable(GatewayError):
    """5xx, timeout, or no slot: transient, and retried before it is raised."""


def _error_from(response: httpx.Response) -> GatewayError:
    try:
        body = response.json().get("error", {})
    except (json.JSONDecodeError, AttributeError):
        body = {}
    # The provider's message can quote our input back; keep type/code only.
    code = body.get("code") or body.get("type")
    message = f"gateway {response.status_code} ({code or 'no code'})"
    if response.status_code in (401, 403):
        return GatewayAuthError(message, status=response.status_code, code=code)
    if response.status_code == 429:
        retry_after = float(response.headers.get("retry-after", "2") or 2)
        return GatewayRateLimited(message, retry_after=retry_after)
    if response.status_code >= 500:
        return GatewayUnavailable(message, status=response.status_code, code=code)
    return GatewayBadRequest(message, status=response.status_code, code=code)


class GatewayClient:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: SecretStr,
        timeout_sec: float,
        limiter: SlotLimiter,
        max_rate_limit_wait_sec: float = 10.0,
    ) -> None:
        self._limiter = limiter
        self._max_rate_wait = max_rate_limit_wait_sec
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/") + "/",
            headers={"Authorization": f"Bearer {api_key.get_secret_value()}"},
            timeout=httpx.Timeout(timeout_sec, connect=10.0),
            limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def warm(self) -> None:
        """Open the TLS connection ahead of time: at session start, never inside a turn."""
        with contextlib.suppress(httpx.HTTPError):
            await self._http.get("models", timeout=5.0)

    async def healthy(self) -> bool:
        try:
            response = await self._http.get("models", timeout=5.0)
        except httpx.HTTPError:
            return False
        return response.status_code == 200

    async def request(
        self,
        method: str,
        path: str,
        *,
        pool: Pool,
        priority: Priority,
        json_body: Mapping[str, Any] | None = None,
        data: Mapping[str, Any] | None = None,
        files: Mapping[str, Any] | None = None,
        max_retries: int = len(_BACKOFF_SEC),
    ) -> httpx.Response:
        attempt = 0
        while True:
            started = time.perf_counter()
            failure: GatewayError
            try:
                async with self._limiter.slot(pool, priority):
                    response = await self._http.request(
                        method, path, json=json_body, data=data, files=files
                    )
            except (httpx.TimeoutException, httpx.TransportError) as error:
                failure = GatewayUnavailable(f"gateway transport: {type(error).__name__}")
            else:
                self._log(path, response, started)
                if response.is_success:
                    return response
                failure = _error_from(response)

            if isinstance(failure, GatewayRateLimited):
                # EC-S-06: honour Retry-After while it fits the caller's budget.
                if failure.retry_after > self._max_rate_wait or attempt >= max_retries:
                    raise failure
                await asyncio.sleep(failure.retry_after)
            elif isinstance(failure, GatewayUnavailable) and attempt < max_retries:
                await asyncio.sleep(_BACKOFF_SEC[min(attempt, len(_BACKOFF_SEC) - 1)])
            else:
                raise failure
            attempt += 1

    async def stream_sse(
        self,
        path: str,
        *,
        pool: Pool,
        priority: Priority,
        json_body: Mapping[str, Any],
    ) -> AsyncIterator[dict[str, Any]]:
        """OpenAI-style SSE. No retry once tokens have started: a half-spoken
        answer cannot be replayed, the caller falls back instead (EC-S-04)."""
        started = time.perf_counter()
        async with self._limiter.slot(pool, priority):
            try:
                async with self._http.stream("POST", path, json=json_body) as response:
                    if not response.is_success:
                        await response.aread()
                        self._log(path, response, started)
                        raise _error_from(response)
                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if payload == "[DONE]":
                            break
                        yield json.loads(payload)
                    self._log(path, response, started)
            except (httpx.TimeoutException, httpx.TransportError) as error:
                raise GatewayUnavailable(f"gateway transport: {type(error).__name__}") from None

    @staticmethod
    def _log(path: str, response: httpx.Response, started: float) -> None:
        log.info(
            "gateway call",
            extra={
                "path": path,
                "status": response.status_code,
                "ms": round((time.perf_counter() - started) * 1000, 1),
                "request_bytes": int(response.request.headers.get("content-length") or 0) or None,
                "response_bytes": int(response.headers.get("content-length") or 0) or None,
                "gateway_request_id": response.headers.get("x-request-id"),
            },
        )
