"""工作階段、問題串、對話輪（SSE）。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from ai_ta.api.deps import get_container
from ai_ta.api.routers._serialize import session_json, thread_json, turn_json
from ai_ta.api.schemas import AskBody, CloseBody, CreateSession, FeedbackBody, FollowupBody, MoreHintsBody, PatchSession
from ai_ta.api.sse import sse_response
from ai_ta.bootstrap import Container
from ai_ta.domain import TurnKind

router = APIRouter(tags=["chat"])


@router.post("/sessions")
def create_session(body: CreateSession, c: Container = Depends(get_container)) -> dict[str, Any]:
    return session_json(c.chat.create_session(title=body.title, phase=body.phase))


@router.get("/sessions")
def list_sessions(include_archived: bool = False, c: Container = Depends(get_container)) -> list[dict[str, Any]]:
    return [session_json(s) for s in c.sessions.list(include_archived=include_archived)]


@router.get("/sessions/{session_id}")
def get_session(session_id: str, c: Container = Depends(get_container)) -> dict[str, Any]:
    s = c.sessions.get(session_id)
    threads = c.threads.list_by_session(s.id)
    return {**session_json(s),
            "threads": [thread_json(t, c.turns.list_by_thread(t.id)) for t in reversed(threads)]}


@router.patch("/sessions/{session_id}")
def patch_session(session_id: str, body: PatchSession, c: Container = Depends(get_container)) -> dict[str, Any]:
    return session_json(c.chat.update_session(session_id, phase=body.phase, archived=body.archived,
                                              title=body.title))


@router.post("/sessions/{session_id}/threads")
async def new_question(session_id: str, body: AskBody, c: Container = Depends(get_container)) -> StreamingResponse:
    """新問題：開新問題串（Tier 1），回傳 SSE。第一個事件是 thread。"""
    thread = c.chat.open_thread(session_id, question=body.question, phase=body.phase)
    req, session, thread = c.chat.prepare(thread.id, TurnKind.ASK, text=body.question, thinking=body.thinking,
                                          phase=body.phase)

    async def events() -> AsyncIterator[tuple[str, dict[str, Any]]]:
        yield "thread", thread_json(thread)
        async for ev in c.chat.stream(req, session, thread, trace=body.trace):
            yield ev

    return sse_response(events())


@router.get("/threads/{thread_id}")
def get_thread(thread_id: str, trace: bool = False, c: Container = Depends(get_container)) -> dict[str, Any]:
    t = c.threads.get(thread_id)
    turns = c.turns.list_by_thread(t.id)
    return {**thread_json(t, turns), "turns": [turn_json(x, trace=trace) for x in turns]}


@router.post("/threads/{thread_id}/messages")
async def followup(thread_id: str, body: FollowupBody, c: Container = Depends(get_container)) -> StreamingResponse:
    req, session, thread = c.chat.prepare(thread_id, TurnKind.FOLLOWUP, text=body.text, thinking=body.thinking,
                                          phase=body.phase)
    return sse_response(c.chat.stream(req, session, thread, trace=body.trace))


@router.post("/threads/{thread_id}/more-hints")
async def more_hints(thread_id: str, body: MoreHintsBody, c: Container = Depends(get_container)) -> StreamingResponse:
    req, session, thread = c.chat.prepare(thread_id, TurnKind.MORE_HINTS, thinking=body.thinking)
    return sse_response(c.chat.stream(req, session, thread, trace=body.trace))


@router.post("/threads/{thread_id}/close")
def close_thread(thread_id: str, body: CloseBody, c: Container = Depends(get_container)) -> dict[str, Any]:
    return thread_json(c.chat.close_thread(thread_id, resolved=body.resolved, note=body.note))


@router.post("/turns/{turn_id}/feedback")
def feedback(turn_id: str, body: FeedbackBody, c: Container = Depends(get_container)) -> dict[str, Any]:
    c.chat.feedback(turn_id, rating=body.rating, comment=body.comment)
    return {"ok": True}


@router.get("/turns/{turn_id}")
def get_turn(turn_id: str, trace: bool = False, c: Container = Depends(get_container)) -> dict[str, Any]:
    return turn_json(c.turns.get(turn_id), trace=trace)
