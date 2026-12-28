"""Ollama adapter：用 httpx.AsyncClient 直接呼叫 REST API，不依賴 SDK，逾時與串流自行控制。

參數對照：
- max_tokens → options.num_predict；context_window → options.num_ctx（一定要明確設定）
- extra.think / extra.keep_alive / extra.format → 最上層欄位；其餘 extra → options
- json_schema → 最上層 format；tools → 最上層 tools
- token 數：prompt_eval_count、eval_count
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

TOP_LEVEL_EXTRA = frozenset({"think", "keep_alive", "format"})


def _finish(reason: str | None) -> str:
    return "length" if reason == "length" else "stop"


class OllamaProvider:
    name = "ollama"

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        timeout_s: float = 120,
        connect_timeout_s: float = 3,
        default_extra: dict[str, Any] | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._model = model
        self._default_extra = dict(default_extra or {})
        self._client = client or httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(timeout_s, connect=connect_timeout_s),
        )
        self._think_unsupported = False

    @property
    def model(self) -> str:
        return self._model

    # ---- 組請求 ----

    def build_payload(
        self, messages: Sequence[ChatMessage], opts: GenerationOptions, *, stream: bool
    ) -> dict[str, Any]:
        options: dict[str, Any] = {
            "temperature": opts.temperature,
            "top_p": opts.top_p,
            "num_predict": opts.max_tokens,
        }
        if opts.context_window:
            options["num_ctx"] = opts.context_window
        if opts.stop:
            options["stop"] = list(opts.stop)
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": [m.model_dump() for m in messages],
            "stream": stream,
        }
        for key, value in {**self._default_extra, **opts.extra}.items():
            if key in TOP_LEVEL_EXTRA:
                payload[key] = value
            else:
                options[key] = value
        if opts.json_schema is not None:
            payload["format"] = opts.json_schema
        if opts.tools:
            payload["tools"] = [t.as_function() for t in opts.tools]
        if self._think_unsupported:
            payload.pop("think", None)
        payload["options"] = options
        return payload

    # ---- 錯誤轉換 ----

    def _raise_for(self, status: int, body: str) -> None:
        lowered = body.lower()
        if status == 404 or ("model" in lowered and "not found" in lowered):
            raise ModelNotFoundError(self._model)
        raise LLMError(f"Ollama 回傳 HTTP {status}：{body[:300]}")

    @staticmethod
    def _is_think_unsupported(status: int, body: str) -> bool:
        return status == 400 and "does not support thinking" in body.lower()

    # ---- LLMProvider ----

    async def chat(self, messages: Sequence[ChatMessage], opts: GenerationOptions) -> ChatResult:
        t0 = time.perf_counter()
        data = await self._post_json("/api/chat", self.build_payload(messages, opts, stream=False))
        message = data.get("message") or {}
        return ChatResult(
            text=message.get("content", ""),
            model=data.get("model", self._model),
            finish_reason=_finish(data.get("done_reason")),  # type: ignore[arg-type]
            prompt_tokens=data.get("prompt_eval_count"),
            completion_tokens=data.get("eval_count"),
            latency_ms=int((time.perf_counter() - t0) * 1000),
            tool_calls=[ToolCall(name=f.get("name", ""), arguments=f.get("arguments") or {})
                        for c in message.get("tool_calls") or [] if (f := c.get("function") or {})],
        )

    async def stream(self, messages: Sequence[ChatMessage], opts: GenerationOptions) -> AsyncIterator[StreamChunk]:
        for attempt in range(2):
            payload = self.build_payload(messages, opts, stream=True)
            try:
                async with self._client.stream("POST", "/api/chat", json=payload) as resp:
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode("utf-8", "replace")
                        if attempt == 0 and self._is_think_unsupported(resp.status_code, body):
                            self._think_unsupported = True
                            continue
                        self._raise_for(resp.status_code, body)
                    async for line in resp.aiter_lines():
                        if not line.strip():
                            continue
                        obj = json.loads(line)
                        if "error" in obj:
                            self._raise_for(500, str(obj["error"]))
                        text = (obj.get("message") or {}).get("content", "")
                        if obj.get("done"):
                            yield StreamChunk(
                                text=text,
                                done=True,
                                finish_reason=_finish(obj.get("done_reason")),  # type: ignore[arg-type]
                                prompt_tokens=obj.get("prompt_eval_count"),
                                completion_tokens=obj.get("eval_count"),
                            )
                            return
                        if text:
                            yield StreamChunk(text=text)
                    return
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                raise LLMUnavailableError(f"無法連線到 Ollama：{e}") from e
            except httpx.TimeoutException as e:
                raise await self._timeout_error(e) from e

    async def health(self) -> ProviderHealth:
        try:
            resp = await self._client.get("/api/version")
            resp.raise_for_status()
            version = resp.json().get("version")
        except (httpx.HTTPError, ValueError) as e:
            return ProviderHealth(ok=False, provider=self.name, detail=f"{LLMUnavailableError.hint}（{e}）")
        try:
            names = {m.name for m in await self.list_models()}
        except LLMError as e:
            return ProviderHealth(ok=False, provider=self.name, detail=str(e), version=version)
        if not _has_model(names, self._model):
            return ProviderHealth(
                ok=False, provider=self.name, version=version, detail=f"模型未下載：`ollama pull {self._model}`"
            )
        return ProviderHealth(ok=True, provider=self.name, version=version, detail=f"模型 {self._model} 已就緒")

    async def list_models(self) -> list[ModelInfo]:
        try:
            resp = await self._client.get("/api/tags")
            resp.raise_for_status()
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise LLMUnavailableError(str(e)) from e
        except httpx.HTTPError as e:
            raise LLMError(str(e)) from e
        out = []
        for m in resp.json().get("models", []):
            details = m.get("details") or {}
            out.append(
                ModelInfo(
                    name=m.get("name") or m.get("model", ""),
                    size_bytes=m.get("size"),
                    family=details.get("family"),
                    parameter_size=details.get("parameter_size"),
                    quantization=details.get("quantization_level"),
                )
            )
        return out

    async def aclose(self) -> None:
        await self._client.aclose()

    # ---- 內部 ----

    async def _timeout_error(self, e: Exception) -> LLMTimeoutError:
        """逾時後請 Ollama 卸載模型（keep_alive: 0），下一次請求會重新載入。

        實測（docs/dev_log.md）：Ollama 0.40 的 runner 偶爾會卡住，GPU 閒置但請求一直沒有回應，之後的請求也全部卡住；
        卸載模型後就恢復。這裡只做「盡力而為」：卸載失敗也照樣回報逾時。
        """
        try:
            await self._client.post("/api/generate", json={"model": self._model, "keep_alive": 0},
                                    timeout=httpx.Timeout(10, connect=3))
            note = "已要求 Ollama 重新載入模型，請再送出一次"
        except httpx.HTTPError:
            note = "也無法要求 Ollama 重新載入模型，請重開 Ollama"
        return LLMTimeoutError(f"Ollama 回應逾時（{e or type(e).__name__}）；{note}")

    async def _post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        for attempt in range(2):
            try:
                resp = await self._client.post(path, json=payload)
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                raise LLMUnavailableError(f"無法連線到 Ollama：{e}") from e
            except httpx.TimeoutException as e:
                raise await self._timeout_error(e) from e
            if resp.status_code >= 400:
                if attempt == 0 and self._is_think_unsupported(resp.status_code, resp.text):
                    self._think_unsupported = True
                    payload = {k: v for k, v in payload.items() if k != "think"}
                    continue
                self._raise_for(resp.status_code, resp.text)
            data: dict[str, Any] = resp.json()
            return data
        raise LLMError("unreachable")  # pragma: no cover


def _has_model(names: set[str], model: str) -> bool:
    """`qwen3:4b` 與 `qwen3:4b`、`bge-m3` 與 `bge-m3:latest` 視為相同。"""
    if model in names:
        return True
    if ":" not in model:
        return f"{model}:latest" in names
    return False
