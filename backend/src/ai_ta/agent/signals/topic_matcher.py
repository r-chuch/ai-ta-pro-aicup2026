"""主題判斷：學生的話和每個主題的問法、關鍵詞比對。

分數 = 最像的一句問法的餘弦相似度＋關鍵詞加分。沒有嵌入模型時只用關鍵詞和字面相似度。
techniques() 用同樣的方式找出學生說的是哪一個做法，所以換一種說法也認得，不必逐一列出用語。
主題向量只算一次，存到 cache_file（主題表或嵌入模型改變時自動重算）。
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ai_ta.domain import Technique, TopicCatalog
from ai_ta.ports.embedding import EmbeddingProvider

KEYWORD_BONUS = 0.05
KEYWORD_BONUS_MAX = 0.12
# 做法的分數＝和做法說明的相似度＋主題分數的一半，再加上「屬於目前的主題」「出現過明確的字眼」
TOPIC_WEIGHT = 0.5
CURRENT_TOPIC_BONUS = 0.05
MENTION_BONUS = 0.10
_SENTENCES = re.compile(r"[^。！？!?\n]{6,}")


@dataclass(frozen=True)
class TopicScore:
    topic_id: str
    score: float
    dense: float
    keywords: tuple[str, ...] = ()


@dataclass(frozen=True)
class TechniqueScore:
    topic_id: str
    technique: Technique
    score: float


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text.lower())


def _mentions(text: str, flat: str, keyword: str) -> bool:
    """訊息裡有沒有這個關鍵詞。短的英文與數字要是完整的一段：「0.3」不算出現在「0.33」，「IR」不算出現在「first」。"""
    k = _norm(keyword)
    if not k.isascii() or len(k) > 4:
        return k in flat
    head = r"(?<![a-z])" if k[0].isalpha() else r"(?<![\d.])"
    tail = r"(?![a-z])" if k[-1].isalpha() else r"(?!\d)"
    return re.search(head + re.escape(k) + tail, text.lower()) is not None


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
        self._techniques = [(t.id, x) for t in catalog for x in t.techniques]
        self._technique_protos: list[tuple[int, str]] = [
            (i, p) for i, (_, x) in enumerate(self._techniques) for p in (x.name, x.pick, x.why, x.code_hint) if p]
        self._vectors: np.ndarray | None = None
        self._cache: dict[str, np.ndarray] = {}

    # ---- 向量 ----

    def _key(self) -> str:
        h = hashlib.sha256((self.embedder.model if self.embedder else "").encode())
        for tid, p in self._protos:
            h.update(f"{tid}\0{p}\0".encode())
        for i, p in self._technique_protos:
            h.update(f"{i}\0{p}\0".encode())
        return h.hexdigest()[:16]

    async def _proto_vectors(self) -> np.ndarray:
        """前面是主題的問法，後面是做法的說明。"""
        if self._vectors is not None:
            return self._vectors
        assert self.embedder is not None
        key = self._key()
        if self.cache_file and self.cache_file.is_file():
            with np.load(self.cache_file) as data:
                if str(data["key"]) == key:
                    self._vectors = data["vectors"]
                    return self._vectors
        texts = [p for _, p in self._protos] + [p for _, p in self._technique_protos]
        vecs = _unit(np.asarray(await self.embedder.embed(texts), dtype=np.float32))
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
            sims = (await self._proto_vectors())[: len(self._protos)] @ v[0]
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
            hits = tuple(k for k in t.keywords if _mentions(text, flat, k))
            bonus = min(KEYWORD_BONUS_MAX, KEYWORD_BONUS * len(hits))
            out.append(TopicScore(t.id, round(dense.get(t.id, 0.0) + bonus, 4), round(dense.get(t.id, 0.0), 4), hits))
        return sorted(out, key=lambda s: -s.score)

    async def techniques(self, text: str, current_topic: str | None = None) -> list[TechniqueScore]:
        """學生說的最像哪一個做法，分數高的在前面。整則訊息和每一句都比對，取最像的。"""
        parts = list(dict.fromkeys([text, *(s.strip() for s in _SENTENCES.findall(text))]))
        v = await self.embed(parts)
        if v is not None:
            sims = ((await self._proto_vectors())[len(self._protos):] @ v.T).max(axis=1)
        else:
            grams = [_bigrams(p) for p in parts]
            sims = np.array([max(len(q & b) / max(1, min(len(q), len(b))) for q in grams)
                             for b in (_bigrams(p) for _, p in self._technique_protos)])
        best = [0.0] * len(self._techniques)
        for (i, _), s in zip(self._technique_protos, sims, strict=True):
            best[i] = max(best[i], float(s))
        topics = {s.topic_id: s.score for s in await self.rank(text)}
        out = []
        for i, (tid, x) in enumerate(self._techniques):
            bonus = CURRENT_TOPIC_BONUS * (tid == current_topic) + MENTION_BONUS * x.mentioned_in(text)
            out.append(TechniqueScore(tid, x, round(best[i] + TOPIC_WEIGHT * topics[tid] + bonus, 4)))
        return sorted(out, key=lambda s: -s.score)


def _unit(m: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(m, axis=1, keepdims=True)
    return m / np.where(n == 0, 1.0, n)
