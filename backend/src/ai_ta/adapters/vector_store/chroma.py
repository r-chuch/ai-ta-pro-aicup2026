"""Chroma 向量庫（可選）：pip install -e ".[chroma]"，設定 rag.vector_store: chroma。"""

from __future__ import annotations

import json
from collections.abc import Collection, Sequence
from pathlib import Path
from typing import Any

from ai_ta.ports.vector_store import Chunk, ScoredChunk


class ChromaVectorStore:
    def __init__(self, path: Path, collection: str = "ai_ta_kb") -> None:
        try:
            import chromadb
        except ImportError as e:  # pragma: no cover
            raise RuntimeError('未安裝 chromadb：pip install -e ".[chroma]"，或改用 rag.vector_store: numpy') from e
        self._client = chromadb.PersistentClient(path=str(path / "chroma"))
        self._col = self._client.get_or_create_collection(collection, metadata={"hnsw:space": "cosine"})

    def upsert(self, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]) -> None:
        if not chunks:
            return
        self._col.upsert(
            ids=[c.id for c in chunks],
            embeddings=[list(v) for v in vectors],
            documents=[c.text for c in chunks],
            metadatas=[{"doc_id": c.doc_id, "chunk_json": json.dumps(c.model_dump(), ensure_ascii=False)}
                       for c in chunks],
        )

    def delete(self, chunk_ids: Collection[str]) -> None:
        if chunk_ids:
            self._col.delete(ids=list(chunk_ids))

    def search(self, vector: Sequence[float], k: int) -> list[ScoredChunk]:
        res: Any = self._col.query(query_embeddings=[list(vector)], n_results=k, include=["metadatas", "distances"])
        out = []
        for r, (meta, dist) in enumerate(zip(res["metadatas"][0], res["distances"][0], strict=True)):
            sim = 1.0 - float(dist)
            out.append(ScoredChunk(chunk=Chunk.model_validate_json(meta["chunk_json"]), score=sim, rank=r + 1,
                                   sources={"dense": sim}))
        return out

    def ids(self) -> set[str]:
        return set(self._col.get(include=[])["ids"])

    def count(self) -> int:
        return int(self._col.count())

    def persist(self) -> None:
        pass  # PersistentClient 自動寫入
