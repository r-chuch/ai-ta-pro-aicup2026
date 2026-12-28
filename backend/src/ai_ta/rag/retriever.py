"""混合檢索：BM25 + 向量 → RRF → Phase 加權 → top_k，並計算檢索信心。

信心（confidence）：
- 有向量檢索時：最終 top_k 裡最高的餘弦相似度。
- 只有 BM25 時：最高分片段涵蓋了多少比例的查詢詞。
兩者尺度不同，各有門檻：min_confidence（向量）與 min_confidence_bm25（只有 BM25）。
信心低於門檻時，prompt 會標註「文件中沒有直接相關內容」，TA 必須說明找不到。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from typing import Literal

from pydantic import BaseModel, Field

from ai_ta.domain import Phase
from ai_ta.ports.embedding import EmbeddingProvider
from ai_ta.ports.vector_store import ScoredChunk
from ai_ta.rag.fusion import apply_phase_boost, rrf
from ai_ta.rag.indexer import KnowledgeIndex

Mode = Literal["hybrid", "bm25", "dense"]
# 程式提示講義（knowledge/curated/code）的 doc_type：只給 Tier 2、3 用，一般檢索一律排除，
# 避免 Tier 1、2 的來源卡片直接露出程式
CODE_HINT = "code_hint"


@dataclass(frozen=True)
class RetrievalParams:
    mode: Mode = "hybrid"
    bm25_k: int = 20
    dense_k: int = 20
    fusion: str = "rrf"
    rrf_k: int = 60
    top_k: int = 4
    min_confidence: float = 0.59
    min_confidence_bm25: float = 0.45
    phase_boost: float = 1.2


class RetrievalResult(BaseModel):
    query: str
    phase: str | None
    mode: str
    chunks: list[ScoredChunk]
    confidence: float
    low_confidence: bool
    timings_ms: dict[str, float] = Field(default_factory=dict)


class HybridRetriever:
    def __init__(self, index: KnowledgeIndex, embedder: EmbeddingProvider | None, params: RetrievalParams) -> None:
        self.index = index
        self.embedder = embedder
        self.params = params

    def effective_mode(self, requested: Mode | None = None) -> Mode:
        mode = requested or self.params.mode
        if mode in ("hybrid", "dense") and (self.embedder is None or self.index.vectors is None
                                            or self.index.vectors.count() == 0):
            return "bm25"
        return mode

    async def search(
        self,
        query: str,
        *,
        phase: Phase | None = None,
        top_k: int | None = None,
        mode: Mode | None = None,
        phase_boost: float | None = None,
        code_hints: bool = False,
    ) -> RetrievalResult:
        """code_hints=False（預設）：排除程式提示講義；True：只查程式提示講義。"""
        p = self.params if top_k is None else replace(self.params, top_k=top_k)
        mode = self.effective_mode(mode)
        n_all = len(self.index.chunks)
        n_hints = sum(CODE_HINT in c.doc_type for c in self.index.chunks.values())

        def pick(results: list[ScoredChunk], k: int) -> list[ScoredChunk]:
            return [sc for sc in results if (CODE_HINT in sc.chunk.doc_type) == code_hints][:k]

        def widen(k: int) -> int:  # 先多取，篩掉另一類之後仍有 k 段
            return n_all if code_hints else k + n_hints

        timings: dict[str, float] = {}
        lists: list[list[ScoredChunk]] = []

        if mode in ("hybrid", "bm25"):
            t = time.perf_counter()
            lists.append(pick(self.index.bm25.search(query, widen(p.bm25_k)), p.bm25_k))
            timings["bm25"] = (time.perf_counter() - t) * 1000
        if mode in ("hybrid", "dense"):
            assert self.embedder is not None and self.index.vectors is not None
            t = time.perf_counter()
            qv = (await self.embedder.embed([query]))[0]
            timings["embed"] = (time.perf_counter() - t) * 1000
            t = time.perf_counter()
            lists.append(pick(self.index.vectors.search(qv, widen(p.dense_k)), p.dense_k))
            timings["dense"] = (time.perf_counter() - t) * 1000

        fused = rrf(lists, p.rrf_k) if len(lists) > 1 else _copy_ranked(lists[0] if lists else [])
        boost = p.phase_boost if phase_boost is None else phase_boost
        fused = apply_phase_boost(fused, phase, boost)
        top = fused[: p.top_k]
        conf = self._confidence(top, mode)
        return RetrievalResult(
            query=query,
            phase=phase.value if phase else None,
            mode=mode,
            chunks=top,
            confidence=round(conf, 4),
            low_confidence=conf < (p.min_confidence if mode in ("hybrid", "dense") else p.min_confidence_bm25),
            timings_ms={k: round(v, 2) for k, v in timings.items()},
        )

    @staticmethod
    def _confidence(top: list[ScoredChunk], mode: Mode) -> float:
        if not top:
            return 0.0
        if mode in ("hybrid", "dense"):
            return max((sc.sources.get("dense", 0.0) for sc in top), default=0.0)
        return max((sc.sources.get("bm25_coverage", 0.0) for sc in top), default=0.0)


def _copy_ranked(results: list[ScoredChunk]) -> list[ScoredChunk]:
    out = [sc.model_copy(deep=True) for sc in results]
    for i, sc in enumerate(out, start=1):
        sc.rank = i
    return out
