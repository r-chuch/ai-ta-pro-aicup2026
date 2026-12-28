"""主題判斷：學生的話和每個主題的問法、關鍵詞比對。

分數 = 最像的一句問法的餘弦相似度＋關鍵詞加分。沒有嵌入模型時只用關鍵詞和字面相似度。
主題向量只算一次，存到 cache_file（主題表或嵌入模型改變時自動重算）。
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ai_ta.domain import TopicCatalog
from ai_ta.ports.embedding import EmbeddingProvider

KEYWORD_BONUS = 0.05
KEYWORD_BONUS_MAX = 0.12


@dataclass(frozen=True)
class TopicScore:
    topic_id: str
    score: float
    dense: float
    keywords: tuple[str, ...] = ()


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text.lower())


def _bigrams(text: str) -> set[str]:
    s = _norm(text)
    return {s[i:i + 2] for i in range(len(s) - 1)}


class TopicMatcher:
    def __init__(self, catalog: TopicCatalog, embedder: EmbeddingProvider | None,
                 cache_file: Path | None = None) -> None:
        self.catalog = catalog
        self.embedder = embedder
        self.cache_file = cache_file
        self._protos: list[tuple[str, str]] = [
            (t.id, p) for t in catalog for p in (t.title, *t.phrases, *(x.name for x in t.techniques))]
        self._vectors: np.ndarray | None = None
        self._cache: dict[str, np.ndarray] = {}

    # ---- 向量 ----

    def _key(self) -> str:
        h = hashlib.sha256((self.embedder.model if self.embedder else "").encode())
        for tid, p in self._protos:
            h.update(f"{tid}\0{p}\0".encode())
        return h.hexdigest()[:16]

    async def _proto_vectors(self) -> np.ndarray:
        if self._vectors is not None:
            return self._vectors
        assert self.embedder is not None
        key = self._key()
        if self.cache_file and self.cache_file.is_file():
            with np.load(self.cache_file) as data:
                if str(data["key"]) == key:
                    self._vectors = data["vectors"]
                    return self._vectors
        vecs = _unit(np.asarray(await self.embedder.embed([p for _, p in self._protos]), dtype=np.float32))
        if self.cache_file:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            np.savez(self.cache_file, key=np.array(key), vectors=vecs)
        self._vectors = vecs
        return vecs

    async def embed(self, texts: Sequence[str]) -> np.ndarray | None:
        """單位向量；同一輪會重複用到同一句話，所以留一份小快取。"""
        if self.embedder is None:
            return None
        todo = [t for t in dict.fromkeys(texts) if t not in self._cache]
        if todo:
            if len(self._cache) > 256:
                self._cache.clear()
            for t, v in zip(todo, _unit(np.asarray(await self.embedder.embed(todo), dtype=np.float32)), strict=True):
                self._cache[t] = v
        return np.stack([self._cache[t] for t in texts])

    async def similarity(self, a: str, b: str) -> float:
        v = await self.embed([a, b])
        if v is None:
            x, y = _bigrams(a), _bigrams(b)
            return len(x & y) / max(1, len(x | y))
        return float(v[0] @ v[1])

    # ---- 主題 ----

    async def rank(self, text: str) -> list[TopicScore]:
        dense: dict[str, float] = {}
        v = await self.embed([text])
        if v is not None:
            sims = await self._proto_vectors() @ v[0]
            for (tid, _), s in zip(self._protos, sims, strict=True):
                dense[tid] = max(dense.get(tid, 0.0), float(s))
        else:
            q = _bigrams(text)
            for tid, p in self._protos:
                b = _bigrams(p)
                dense[tid] = max(dense.get(tid, 0.0), len(q & b) / max(1, min(len(q), len(b))))
        flat = _norm(text)
        out = []
        for t in self.catalog:
            hits = tuple(k for k in t.keywords if _norm(k) in flat)
            bonus = min(KEYWORD_BONUS_MAX, KEYWORD_BONUS * len(hits))
            out.append(TopicScore(t.id, round(dense.get(t.id, 0.0) + bonus, 4), round(dense.get(t.id, 0.0), 4), hits))
        return sorted(out, key=lambda s: -s.score)


def _unit(m: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(m, axis=1, keepdims=True)
    return m / np.where(n == 0, 1.0, n)
