"""BM25 關鍵字索引（rank-bm25 + jieba）。語料小，每次載入時在記憶體重建即可（< 1 秒）。"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from rank_bm25 import BM25Okapi

from ai_ta.ports.vector_store import Chunk, ScoredChunk
from ai_ta.rag.tokenizer import Tokenizer


class BM25Index:
    def __init__(self, tokenizer: Tokenizer) -> None:
        self._tok = tokenizer
        self._chunks: list[Chunk] = []
        self._bm25: BM25Okapi | None = None
        self._doc_tokens: list[set[str]] = []

    def build(self, chunks: Sequence[Chunk]) -> None:
        self._chunks = list(chunks)
        corpus = [self._tok.tokenize(c.embed_text()) for c in self._chunks]
        self._doc_tokens = [set(t) for t in corpus]
        self._bm25 = BM25Okapi([t or ["∅"] for t in corpus]) if corpus else None

    def count(self) -> int:
        return len(self._chunks)

    def search(self, query: str, k: int) -> list[ScoredChunk]:
        if self._bm25 is None:
            return []
        q = self._tok.tokenize(query)
        if not q:
            return []
        scores = np.asarray(self._bm25.get_scores(q))
        top = np.argsort(-scores)[:k]
        qset = set(q)
        out = []
        for r, i in enumerate(top):
            if scores[i] <= 0:
                break
            coverage = len(qset & self._doc_tokens[i]) / len(qset)
            out.append(
                ScoredChunk(chunk=self._chunks[i], score=float(scores[i]), rank=r + 1,
                            sources={"bm25": float(scores[i]), "bm25_coverage": coverage})
            )
        return out
