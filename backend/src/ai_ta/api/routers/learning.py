"""學習地圖：路線圖、便利貼牆、引導式複習。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from ai_ta.api.deps import get_container
from ai_ta.api.schemas import NoteBody, NotePatch, ReviewBody
from ai_ta.bootstrap import Container

router = APIRouter(prefix="/map", tags=["map"])


@router.get("")
def overview(c: Container = Depends(get_container)) -> dict[str, Any]:
    return c.learning_map.overview()


@router.get("/topics/{topic_id}")
def topic(topic_id: str, c: Container = Depends(get_container)) -> dict[str, Any]:
    return c.learning_map.topic(topic_id)


@router.post("/topics/{topic_id}/review")
async def review(topic_id: str, body: ReviewBody, c: Container = Depends(get_container)) -> dict[str, Any]:
    """引導式複習：學生寫重點，指出還沒提到的部分，不直接說答案。"""
    return await c.learning_map.review(topic_id, body.text)


@router.post("/notes")
def add_note(body: NoteBody, c: Container = Depends(get_container)) -> dict[str, Any]:
    n = c.learning_map.add_note(body.topic_id, body.type, body.text, x=body.x, y=body.y)
    return c.learning_map.note_json(n)


@router.patch("/notes/{note_id}")
def update_note(note_id: str, body: NotePatch, c: Container = Depends(get_container)) -> dict[str, Any]:
    return c.learning_map.note_json(c.learning_map.update_note(note_id, **body.model_dump(exclude_unset=True)))
