"""glm-5.3-flash on the Zehnmind gateway (OpenAI-compatible chat completions)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from app.adapters.gateway.client import GatewayClient
from app.adapters.gateway.limiter import Priority
from app.adapters.llm.base import ChatMessage, JsonSchema, LLMDelta, LLMResult, ReasoningEffort


class ZehnLLM:
    def __init__(self, client: GatewayClient, *, model: str) -> None:
        self._client = client
        self._model = model

    def _body(
        self,
        messages: list[ChatMessage],
        *,
        max_tokens: int,
        temperature: float | None,
        reasoning_effort: ReasoningEffort | None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self._model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            # Reasoning tokens count against max_tokens (stack.md §7): a
            # grading call at "high"/"max" must raise it or end with
            # finish_reason=length.
            "max_tokens": max_tokens,
        }
        if temperature is not None:
            body["temperature"] = temperature
        if reasoning_effort is not None:
            body["reasoning_effort"] = reasoning_effort
        return body

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        priority: Priority,
        max_tokens: int = 1024,
        temperature: float | None = None,
        json_schema: JsonSchema | None = None,
        reasoning_effort: ReasoningEffort | None = None,
        seed: int | None = None,
    ) -> LLMResult:
        body = self._body(
            messages,
            max_tokens=max_tokens,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
        )
        if json_schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": json_schema.name, "schema": json_schema.schema},
            }
        if seed is not None:
            # Not documented by the gateway; sent anyway and recorded, because
            # an unrecorded seed makes a reproducibility claim unfalsifiable.
            body["seed"] = seed
        response = await self._client.request(
            "POST", "chat/completions", pool="llm", priority=priority, json_body=body
        )
        payload = response.json()
        choice = payload["choices"][0]
        usage = payload.get("usage") or {}
        return LLMResult(
            text=choice["message"].get("content") or "",
            model=payload.get("model") or self._model,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            finish_reason=choice.get("finish_reason"),
        )

    async def stream(
        self,
        messages: list[ChatMessage],
        *,
        priority: Priority,
        max_tokens: int = 512,
        temperature: float | None = None,
        reasoning_effort: ReasoningEffort | None = None,
    ) -> AsyncIterator[LLMDelta]:
        body = self._body(
            messages,
            max_tokens=max_tokens,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
        )
        body["stream"] = True
        body["stream_options"] = {"include_usage": True}
        model = self._model
        prompt_tokens = completion_tokens = 0
        finish_reason: str | None = None
        parts: list[str] = []
        async for chunk in self._client.stream_sse(
            "chat/completions", pool="llm", priority=priority, json_body=body
        ):
            model = chunk.get("model") or model
            usage = chunk.get("usage")
            if usage:
                prompt_tokens = int(usage.get("prompt_tokens") or 0)
                completion_tokens = int(usage.get("completion_tokens") or 0)
            for choice in chunk.get("choices") or []:
                delta = (choice.get("delta") or {}).get("content") or ""
                finish_reason = choice.get("finish_reason") or finish_reason
                if delta:
                    parts.append(delta)
                    yield LLMDelta(text=delta)
        text = "".join(parts)
        if completion_tokens == 0:
            completion_tokens = max(1, len(text) // 4)  # estimate when usage is not streamed
        yield LLMDelta(
            text="",
            final=LLMResult(
                text=text,
                model=model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                finish_reason=finish_reason,
            ),
        )
