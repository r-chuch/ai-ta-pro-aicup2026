"""Ollama 嵌入：POST /api/embed，input: [...]。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import httpx

from ai_ta.ports.llm import LLMError, LLMTimeoutError, LLMUnavailableError, ModelNotFoundError


class OllamaEmbedding:
    name = "ollama"

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        batch_size: int = 16,
        options: dict[str, Any] | None = None,
        timeout_s: float = 120,
        keep_alive: str | None = "30m",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.model = model
        self._batch = max(1, batch_size)
        self._options = dict(options or {})
        self._keep_alive = keep_alive
        self._client = client or httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=httpx.Timeout(timeout_s, connect=3)
        )

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self._batch):
            out.extend(await self._embed_batch(list(texts[i : i + self._batch])))
        return out

    async def _embed_batch(self, batch: list[str]) -> list[list[float]]:
        payload: dict[str, Any] = {"model": self.model, "input": batch}
        if self._options:
            payload["options"] = self._options
        if self._keep_alive:
            payload["keep_alive"] = self._keep_alive
        try:
            resp = await self._client.post("/api/embed", json=payload)
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise LLMUnavailableError(f"無法連線到 Ollama：{e}") from e
        except httpx.TimeoutException as e:
            raise LLMTimeoutError(str(e)) from e
        if resp.status_code == 404 or (resp.status_code >= 400 and "not found" in resp.text.lower()):
            raise ModelNotFoundError(self.model)
        if resp.status_code >= 400:
            raise LLMError(f"Ollama /api/embed HTTP {resp.status_code}：{resp.text[:300]}")
        vectors: list[list[float]] = resp.json()["embeddings"]
        return vectors

    async def aclose(self) -> None:
        await self._client.aclose()
