"""NumPy 向量庫：暴力餘弦相似度，持久化成 vectors.npy + chunks.jsonl。

語料只有數百個片段，暴力搜尋 < 1 ms，不需要額外的向量資料庫服務。
path=None 時只存在記憶體（測試用，vector_store: memory）。見 docs/adr/ADR-0004-vector-store.md。
"""

from __future__ import annotations

import json
from collections.abc import Collection, Sequence
from pathlib import Path

import numpy as np

from ai_ta.ports.vector_store import Chunk, ScoredChunk


class NumpyVectorStore:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._chunks: dict[str, Chunk] = {}
        self._vectors: dict[str, np.ndarray] = {}
        self._matrix: np.ndarray | None = None
        self._order: list[str] = []
        if path is not None:
            self._load()

    # ---- 持久化 ----

    def _files(self) -> tuple[Path, Path]:
        assert self._path is not None
        return self._path / "vectors.npy", self._path / "vector_chunks.jsonl"

    def _load(self) -> None:
        vec_file, meta_file = self._files()
        if not (vec_file.exists() and meta_file.exists()):
            return
        mat = np.load(vec_file)
        lines = meta_file.read_text(encoding="utf-8").splitlines()
        for row, line in zip(mat, lines, strict=True):
            c = Chunk.model_validate_json(line)
            self._chunks[c.id] = c
            self._vectors[c.id] = row.astype(np.float32)
        self._matrix = None

    def persist(self) -> None:
        if self._path is None:
            return
        self._path.mkdir(parents=True, exist_ok=True)
        vec_file, meta_file = self._files()
        ids = list(self._chunks)
        mat = np.stack([self._vectors[i] for i in ids]) if ids else np.zeros((0, 0), np.float32)
        np.save(vec_file, mat)
        meta_file.write_text(
            "".join(json.dumps(self._chunks[i].model_dump(), ensure_ascii=False) + "\n" for i in ids),
            encoding="utf-8",
        )

    # ---- VectorStore ----

    def upsert(self, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]) -> None:
        for c, v in zip(chunks, vectors, strict=True):
            arr = np.asarray(v, dtype=np.float32)
            n = float(np.linalg.norm(arr)) or 1.0
            self._chunks[c.id] = c
            self._vectors[c.id] = arr / n
        self._matrix = None

    def delete(self, chunk_ids: Collection[str]) -> None:
        for cid in chunk_ids:
            self._chunks.pop(cid, None)
            self._vectors.pop(cid, None)
        self._matrix = None

    def ids(self) -> set[str]:
        return set(self._chunks)

    def count(self) -> int:
        return len(self._chunks)

    def search(self, vector: Sequence[float], k: int) -> list[ScoredChunk]:
        if not self._chunks:
            return []
        if self._matrix is None:
            self._order = list(self._chunks)
            self._matrix = np.stack([self._vectors[i] for i in self._order])
        q = np.asarray(vector, dtype=np.float32)
        q = q / (float(np.linalg.norm(q)) or 1.0)
        sims = self._matrix @ q
        top = np.argsort(-sims)[:k]
        return [
            ScoredChunk(chunk=self._chunks[self._order[i]], score=float(sims[i]), rank=r + 1,
                        sources={"dense": float(sims[i])})
            for r, i in enumerate(top)
        ]
