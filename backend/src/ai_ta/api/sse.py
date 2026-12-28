"""SSE 編碼。前端用 fetch + ReadableStream 讀（POST 不能用 EventSource）。"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi.responses import StreamingResponse

SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"}


def encode(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def sse_response(events: AsyncIterator[tuple[str, dict[str, Any]]]) -> StreamingResponse:
    async def gen() -> AsyncIterator[str]:
        async for event, data in events:
            yield encode(event, data)

    return StreamingResponse(gen(), media_type="text/event-stream", headers=SSE_HEADERS)
