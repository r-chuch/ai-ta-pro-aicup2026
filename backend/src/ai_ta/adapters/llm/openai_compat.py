"""OpenAI 相容 adapter：LM Studio、vLLM、llama.cpp server，也可接 OpenAI（基準測試用，可選）。

金鑰從環境變數讀取（設定 llm.api_key_env），不寫進紀錄。
"""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from ai_ta.ports.llm import (
    ChatMessage,
    ChatResult,
    GenerationOptions,
    LLMError,
    LLMTimeoutError,
    LLMUnavailableError,
    ModelInfo,
    ModelNotFoundError,
    ProviderHealth,
    StreamChunk,
    ToolCall,
)

_OLLAMA_ONLY = frozenset({"think", "keep_alive", "num_gpu", "num_ctx"})


def _tool_calls(raw: list[dict[str, Any]] | None) -> list[ToolCall]:
    """OpenAI 格式的 arguments 是 JSON 字串；解析不了的呼叫直接略過。"""
    out = []
    for c in raw or []:
        f = c.get("function") or {}
        try:
            args = json.loads(f.get("arguments") or "{}")
        except ValueError:
            continue
        if f.get("name") and isinstance(args, dict):
            out.append(ToolCall(name=f["name"], arguments=args))
    return out


class OpenAICompatProvider:
    name = "openai_compat"

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout_s: float = 120,
        connect_timeout_s: float = 3,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        base = base_url.rstrip("/")
        if not base.endswith("/v1"):
            base += "/v1"
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._model = model
        self._client = client or httpx.AsyncClient(
            base_url=base, headers=headers, timeout=httpx.Timeout(timeout_s, connect=connect_timeout_s)
        )

    @property
    def model(self) -> str:
        return self._model

    def build_payload(
        self, messages: Sequence[ChatMessage], opts: GenerationOptions, *, stream: bool
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": [m.model_dump() for m in messages],
            "temperature": opts.temperature,
            "top_p": opts.top_p,
            "max_tokens": opts.max_tokens,
            "stream": stream,
        }
        if opts.stop:
            payload["stop"] = list(opts.stop)
        if stream:
            payload["stream_options"] = {"include_usage": True}
        if opts.json_schema is not None:
            payload["response_format"] = {"type": "json_schema",
                                          "json_schema": {"name": "reply", "schema": opts.json_schema}}
        if opts.tools:
            payload["tools"] = [t.as_function() for t in opts.tools]
        payload.update({k: v for k, v in opts.extra.items() if k not in _OLLAMA_ONLY})
        return payload

    def _raise_for(self, status: int, body: str) -> None:
        if status == 404:
            raise ModelNotFoundError(self._model)
        raise LLMError(f"HTTP {status}：{body[:300]}")

    async def chat(self, messages: Sequence[ChatMessage], opts: GenerationOptions) -> ChatResult:
        t0 = time.perf_counter()
        try:
            resp = await self._client.post("/chat/completions", json=self.build_payload(messages, opts, stream=False))
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise LLMUnavailableError(str(e)) from e
        except httpx.TimeoutException as e:
            raise LLMTimeoutError(str(e)) from e
        if resp.status_code >= 400:
            self._raise_for(resp.status_code, resp.text)
        data = resp.json()
        choice = data["choices"][0]
        usage = data.get("usage") or {}
        return ChatResult(
            text=choice["message"].get("content") or "",
            model=data.get("model", self._model),
            finish_reason="length" if choice.get("finish_reason") == "length" else "stop",
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            latency_ms=int((time.perf_counter() - t0) * 1000),
            tool_calls=_tool_calls(choice["message"].get("tool_calls")),
        )

    async def stream(self, messages: Sequence[ChatMessage], opts: GenerationOptions) -> AsyncIterator[StreamChunk]:
        finish: str | None = None
        usage: dict[str, Any] = {}
        try:
            async with self._client.stream(
                "POST", "/chat/completions", json=self.build_payload(messages, opts, stream=True)
            ) as resp:
                if resp.status_code >= 400:
                    self._raise_for(resp.status_code, (await resp.aread()).decode("utf-8", "replace"))
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    obj = json.loads(data)
                    usage = obj.get("usage") or usage
                    for choice in obj.get("choices", []):
                        finish = choice.get("finish_reason") or finish
                        text = (choice.get("delta") or {}).get("content")
                        if text:
                            yield StreamChunk(text=text)
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise LLMUnavailableError(str(e)) from e
        except httpx.TimeoutException as e:
            raise LLMTimeoutError(str(e)) from e
        yield StreamChunk(
            done=True,
            finish_reason="length" if finish == "length" else "stop",
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
        )

    async def health(self) -> ProviderHealth:
        try:
            models = await self.list_models()
        except LLMError as e:
            return ProviderHealth(ok=False, provider=self.name, detail=str(e))
        ok = any(m.name == self._model for m in models) or not models
        return ProviderHealth(ok=ok, provider=self.name, detail="" if ok else f"伺服器上沒有模型 {self._model}")

    async def list_models(self) -> list[ModelInfo]:
        try:
            resp = await self._client.get("/models")
            resp.raise_for_status()
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise LLMUnavailableError(str(e)) from e
        except httpx.HTTPError as e:
            raise LLMError(str(e)) from e
        return [ModelInfo(name=m["id"]) for m in resp.json().get("data", [])]

    async def aclose(self) -> None:
        await self._client.aclose()
