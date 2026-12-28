"""知識庫：文件清單、檢索測試、重建索引。"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException

from ai_ta.api.deps import get_container
from ai_ta.api.schemas import ReindexBody
from ai_ta.bootstrap import Container
from ai_ta.domain import Phase
from ai_ta.tutor.steps import source_cards

router = APIRouter(prefix="/kb", tags=["kb"])


@router.get("/documents")
def documents(c: Container = Depends(get_container)) -> dict[str, Any]:
    return c.kb.documents()


@router.get("/documents/{doc_id}/chunks")
def doc_chunks(doc_id: str, c: Container = Depends(get_container)) -> list[dict[str, Any]]:
    return [ch.model_dump() for ch in c.kb.chunks_of(doc_id)]


@router.get("/chunks/{chunk_id}")
def chunk(chunk_id: str, c: Container = Depends(get_container)) -> dict[str, Any]:
    ch = c.kb.chunk(chunk_id)
    if ch is None:
        raise HTTPException(404, {"code": "not_found", "message": f"找不到片段 {chunk_id}"})
    return ch.model_dump()


@router.get("/search")
async def search(
    q: str,
    phase: Phase | None = None,
    top_k: int | None = None,
    mode: Literal["hybrid", "bm25", "dense"] | None = None,
    c: Container = Depends(get_container),
) -> dict[str, Any]:
    res = await c.kb.search(q, phase=phase, top_k=top_k, mode=mode)
    return {"query": res.query, "phase": res.phase, "mode": res.mode, "confidence": res.confidence,
            "low_confidence": res.low_confidence, "timings_ms": res.timings_ms, "chunks": source_cards(res)}


@router.post("/reindex")
async def reindex(body: ReindexBody, c: Container = Depends(get_container)) -> dict[str, Any]:
    return c.kb.start_reindex(full=body.full).model_dump(mode="json")


@router.get("/reindex")
def reindex_status(c: Container = Depends(get_container)) -> dict[str, Any]:
    return c.kb.job.model_dump(mode="json")
