"""反思、稽核驗證、事件查詢、匯出。"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from ai_ta.api.deps import get_container
from ai_ta.api.schemas import ReflectionBody
from ai_ta.bootstrap import Container
from ai_ta.domain import Phase
from ai_ta.ports.audit import AuditFilter
from ai_ta.services.reflection import count_words

router = APIRouter(tags=["records"])

MEDIA = {"jsonl": "application/x-ndjson", "md": "text/markdown", "html": "text/html"}


@router.get("/reflections")
def reflections(c: Container = Depends(get_container)) -> dict[str, Any]:
    return {"min_words": c.reflections.min_words, "max_words": c.reflections.max_words,
            "phases": [s.model_dump(mode="json") if s else None for s in c.reflections.status()]}


@router.get("/reflections/{phase}")
def get_reflection(phase: Phase, c: Container = Depends(get_container)) -> dict[str, Any]:
    versions = c.reflections.versions(phase)
    return {"phase": phase.value, "latest": versions[-1].model_dump(mode="json") if versions else None,
            "versions": [v.model_dump(mode="json") for v in versions],
            "min_words": c.reflections.min_words, "max_words": c.reflections.max_words}


@router.put("/reflections/{phase}")
def put_reflection(phase: Phase, body: ReflectionBody, c: Container = Depends(get_container)) -> dict[str, Any]:
    r = c.reflections.save(phase, body.text, body.linked_turn_ids)
    return {**r.model_dump(mode="json"), "in_range": c.reflections.in_range(r.cjk_chars, r.en_words)}


@router.post("/reflections/count")
def count(body: ReflectionBody) -> dict[str, int]:
    cjk, en = count_words(body.text)
    return {"cjk_chars": cjk, "en_words": en}


@router.get("/audit/verify")
def verify(c: Container = Depends(get_container)) -> dict[str, Any]:
    return c.audit_service.verify().model_dump()


@router.get("/audit/events")
def events(thread_id: str | None = None, session_id: str | None = None, types: str | None = None,
           limit: int = 500, c: Container = Depends(get_container)) -> list[dict[str, Any]]:
    flt = AuditFilter(thread_id=thread_id, session_id=session_id, types=types.split(",") if types else None)
    evs = list(c.audit.iter_events(flt))[-limit:]
    return [e.model_dump(mode="json") for e in evs]


@router.get("/exports")
def export(format: Literal["jsonl", "md", "html"] = "md", phase: Phase | None = None,
           c: Container = Depends(get_container)) -> Response:
    res = c.audit_service.export(format, phase=phase)
    return Response(
        content=res.content.encode("utf-8"),
        media_type=f"{MEDIA[format]}; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{res.filename}"',
                 "X-Head-Hash": res.head_hash, "X-Export-Path": res.path},
    )
