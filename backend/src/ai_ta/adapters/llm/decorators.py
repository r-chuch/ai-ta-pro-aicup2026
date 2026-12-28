"""Provider 裝飾器：任何 provider 外面都可以再包一層，功能和 provider 互不影響。

- RetryingProvider：只對連線錯誤重試（tenacity）。串流只在還沒收到任何片段前重試。
- ConcurrencyLimitedProvider：只有一張 GPU，同時只跑 max_concurrency 個生成；`queued` 給 UI 顯示「排隊中」。
- TracingProvider：記錄耗時與 token 數。
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Sequence
from contextlib import aclosing

from tenacity import AsyncRetrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from ai_ta.ports.llm import (
    ChatMessage,
    ChatResult,
    GenerationOptions,
    LLMProvider,
    LLMUnavailableError,
    ModelInfo,
    ProviderHealth,
    StreamChunk,
)

log = logging.getLogger("ai_ta.llm")


class _Delegating:
    def __init__(self, inner: LLMProvider) -> None:
        self.inner = inner
        self.name = inner.name

    @property
    def model(self) -> str:
        return self.inner.model

    async def health(self) -> ProviderHealth:
        return await self.inner.health()

    async def list_models(self) -> list[ModelInfo]:
        return await self.inner.list_models()

    async def aclose(self) -> None:
        close = getattr(self.inner, "aclose", None)
        if close is not None:
            await close()


class RetryingProvider(_Delegating):
    def __init__(self, inner: LLMProvider, *, attempts: int = 3, wait_s: float = 0.5) -> None:
        super().__init__(inner)
        self._attempts = max(1, attempts)
        self._wait = wait_s

    def _retrying(self) -> AsyncRetrying:
        return AsyncRetrying(
            stop=stop_after_attempt(self._attempts),
            wait=wait_exponential(multiplier=self._wait, max=4),
            retry=retry_if_exception_type(LLMUnavailableError),
            reraise=True,
        )

    async def chat(self, messages: Sequence[ChatMessage], opts: GenerationOptions) -> ChatResult:
        async for attempt in self._retrying():
            with attempt:
                return await self.inner.chat(messages, opts)
        raise AssertionError("unreachable")  # pragma: no cover

    async def stream(self, messages: Sequence[ChatMessage], opts: GenerationOptions) -> AsyncIterator[StreamChunk]:
        for i in range(self._attempts):
            started = False
            try:
                async with aclosing(self.inner.stream(messages, opts)) as inner:  # type: ignore[type-var]
                    async for chunk in inner:
                        started = True
                        yield chunk
                return
            except LLMUnavailableError:
                if started or i == self._attempts - 1:
                    raise
                await asyncio.sleep(self._wait * (2**i))


class ConcurrencyLimitedProvider(_Delegating):
    def __init__(self, inner: LLMProvider, *, limit: int = 1, semaphore: asyncio.Semaphore | None = None) -> None:
        """semaphore：多個模型共用同一張 GPU 時傳入同一個，全部加起來不超過上限。"""
        super().__init__(inner)
        self._sem = semaphore or asyncio.Semaphore(max(1, limit))
        self.waiting = 0

    @property
    def busy(self) -> bool:
        return self._sem.locked()

    async def _acquire(self) -> None:
        self.waiting += 1
        try:
            await self._sem.acquire()
        finally:
            self.waiting -= 1

    async def chat(self, messages: Sequence[ChatMessage], opts: GenerationOptions) -> ChatResult:
        await self._acquire()
        try:
            return await self.inner.chat(messages, opts)
        finally:
            self._sem.release()

    async def stream(self, messages: Sequence[ChatMessage], opts: GenerationOptions) -> AsyncIterator[StreamChunk]:
        await self._acquire()
        try:
            async with aclosing(self.inner.stream(messages, opts)) as inner:  # type: ignore[type-var]
                async for chunk in inner:
                    yield chunk
        finally:
            self._sem.release()


class TracingProvider(_Delegating):
    async def chat(self, messages: Sequence[ChatMessage], opts: GenerationOptions) -> ChatResult:
        result = await self.inner.chat(messages, opts)
        log.info(
            "llm.chat model=%s latency_ms=%s prompt_tokens=%s completion_tokens=%s",
            result.model, result.latency_ms, result.prompt_tokens, result.completion_tokens,
        )
        return result

    async def stream(self, messages: Sequence[ChatMessage], opts: GenerationOptions) -> AsyncIterator[StreamChunk]:
        t0 = time.perf_counter()
        async with aclosing(self.inner.stream(messages, opts)) as inner:  # type: ignore[type-var]
            async for chunk in inner:
                if chunk.done:
                    log.info(
                        "llm.stream model=%s latency_ms=%d prompt_tokens=%s completion_tokens=%s",
                        self.model, int((time.perf_counter() - t0) * 1000), chunk.prompt_tokens,
                        chunk.completion_tokens,
                    )
                yield chunk
