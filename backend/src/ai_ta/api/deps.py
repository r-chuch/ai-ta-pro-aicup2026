"""FastAPI 依賴：從 app.state 取出 composition root 組好的 Container。"""

from __future__ import annotations

from fastapi import Request

from ai_ta.bootstrap import Container


def get_container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container
