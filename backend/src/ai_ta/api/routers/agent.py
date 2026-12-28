"""新版對話：單一輸入框、自動判斷新問題與層級（SSE），以及歷史對話。"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from ai_ta.api.deps import get_container
from ai_ta.api.schemas import MessageBody, TraceBody
from ai_ta.api.sse import sse_response
from ai_ta.bootstrap import Container
from ai_ta.domain import Phase

router = APIRouter(tags=["agent"])


@router.post("/chat/messages")
async def send_message(body: MessageBody, c: Container = Depends(get_container)) -> StreamingResponse:
    """事件順序：thread → signals → status… → sources → message → notes → trace → done；失敗時是 error。"""
    if body.session_id:
        c.sessions.get(body.session_id)  # 不存在就直接回 404，不開串流
    return sse_response(c.agent_chat.stream(
        lambda sink: c.agent_chat.send(body.text, session_id=body.session_id, sink=sink), trace=body.trace))


@router.post("/turns/{turn_id}/as-new-question")
async def as_new_question(turn_id: str, body: TraceBody, c: Container = Depends(get_container)) -> StreamingResponse:
    """學生更正「這是新問題」：重新開一題回答。只能更正最新的一輪，不會提高層級。"""
    c.agent_chat.check_correctable(turn_id)
    return sse_response(c.agent_chat.stream(
        lambda sink: c.agent_chat.as_new_question(turn_id, sink=sink), trace=body.trace))


@router.get("/chat/sessions/{session_id}")
def conversation(session_id: str, c: Container = Depends(get_container)) -> dict[str, Any]:
    """一段對話的全部訊息，附每輪的層級、判讀結果與便利貼。"""
    return c.history.conversation(session_id)


@router.get("/history")
def history(q: str = "", phase: Phase | None = None, topic: str | None = None,
            status: Literal["open", "needs_help", "resolved", "resumed"] | None = None,
            c: Container = Depends(get_container)) -> list[dict[str, Any]]:
    return c.history.search(query=q, phase=phase, topic_id=topic, status=status)
