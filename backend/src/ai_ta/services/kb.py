"""KBService：知識庫文件清單、檢索測試、重建索引（背景工作，回報進度）。"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Literal

from pydantic import BaseModel, Field

from ai_ta.domain import Phase
from ai_ta.ports.vector_store import Chunk
from ai_ta.rag.indexer import Indexer, IngestReport, KnowledgeIndex
from ai_ta.rag.retriever import HybridRetriever, RetrievalResult

log = logging.getLogger("ai_ta.kb")


class ReindexJob(BaseModel):
    state: Literal["idle", "running", "done", "error"] = "idle"
    full: bool = False
    messages: list[str] = Field(default_factory=list)
    report: IngestReport | None = None
    error: str | None = None


class KBService:
    def __init__(self, *, index: KnowledgeIndex, indexer: Indexer, retriever: HybridRetriever) -> None:
        self.index = index
        self.indexer = indexer
        self.retriever = retriever
        self.job = ReindexJob()
        self._task: asyncio.Task[None] | None = None

    def documents(self) -> dict[str, Any]:
        man = self.index.manifest
        return {
            "built_at": man.built_at,
            "embedding_model": man.embedding_model,
            "chunk_params": man.chunk_params,
            "n_chunks": len(self.index.chunks),
            "n_vectors": self.index.vectors.count() if self.index.vectors else 0,
            "retrieval_mode": self.retriever.effective_mode(),
            "documents": [
                {**d.model_dump(exclude={"chunk_ids"}), "n_chunks": d.n_chunks} for d in man.docs.values()
            ],
        }

    async def search(self, q: str, *, phase: Phase | None = None, top_k: int | None = None,
                     mode: Literal["hybrid", "bm25", "dense"] | None = None) -> RetrievalResult:
        return await self.retriever.search(q, phase=phase, top_k=top_k, mode=mode)

    @property
    def chunks(self) -> dict[str, Chunk]:
        return self.index.chunks

    def chunk(self, chunk_id: str) -> Chunk | None:
        return self.index.get(chunk_id)

    def chunks_of(self, doc_id: str) -> list[Chunk]:
        # 文件清單用的是來源清單的編號，片段的 doc_id 可能是檔頭寫的 id，所以從清單記的片段編號找
        entry = self.index.manifest.docs.get(doc_id)
        found = (self.index.get(cid) for cid in (entry.chunk_ids if entry else []))
        return sorted((c for c in found if c is not None), key=lambda c: c.ord)

    async def reindex(self, *, full: bool = False) -> IngestReport:
        self.job = ReindexJob(state="running", full=full)
        try:
            report = await self.indexer.ingest(full=full, progress=self.job.messages.append)
        except Exception as e:
            self.job.state = "error"
            self.job.error = f"{e.__class__.__name__}: {e}"
            raise
        self.job.state = "done"
        self.job.report = report
        return report

    def start_reindex(self, *, full: bool = False) -> ReindexJob:
        if self._task and not self._task.done():
            return self.job

        async def _run() -> None:
            try:
                await self.reindex(full=full)
            except Exception:
                log.exception("reindex failed")

        self.job = ReindexJob(state="running", full=full)
        self._task = asyncio.create_task(_run())
        return self.job
