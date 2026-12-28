"""FastAPI app：REST + SSE。`ai-ta serve` 啟動；若 frontend/dist 存在就一併提供網頁。"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ai_ta import __version__
from ai_ta.api.routers import ALL
from ai_ta.bootstrap import Container
from ai_ta.config import Settings, load_settings
from ai_ta.domain import DomainError
from ai_ta.ports.llm import LLMError
from ai_ta.services.errors import to_user_error

log = logging.getLogger("ai_ta.api")


def create_app(settings: Settings | None = None, *, container: Container | None = None) -> FastAPI:
    settings = settings or (container.settings if container else load_settings())

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.container = container or Container(settings)
        if not app.state.container.index.ready:
            log.warning("知識庫索引尚未建立，請執行 `ai-ta ingest`")
        yield
        await app.state.container.chat.wait_idle()
        await app.state.container.agent_chat.wait_idle()
        if container is None:
            await app.state.container.aclose()

    app = FastAPI(title="AI TA — AI CUP 2026 太陽能板瑕疵檢測與根因分析", version=__version__, lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=settings.api.cors_origins, allow_methods=["*"],
                       allow_headers=["*"], expose_headers=["Content-Disposition", "X-Head-Hash", "X-Export-Path"])

    @app.exception_handler(DomainError)
    @app.exception_handler(LLMError)
    async def _known(request: Request, exc: Exception) -> JSONResponse:
        err = to_user_error(exc)
        return JSONResponse({"detail": {"code": err.code, "message": err.message, "hint": err.hint}},
                            status_code=err.status)

    @app.exception_handler(ValueError)
    async def _value(request: Request, exc: ValueError) -> JSONResponse:
        if isinstance(exc, RequestValidationError):  # pragma: no cover
            raise exc
        return JSONResponse({"detail": {"code": "invalid", "message": str(exc), "hint": ""}}, status_code=400)

    for r in ALL:
        app.include_router(r, prefix="/api")

    @app.get("/api", include_in_schema=False)
    def api_root() -> dict[str, str]:
        return {"app": "ai-ta", "version": __version__, "docs": "/docs"}

    dist = settings.home / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            f = dist / path
            if path and f.is_file() and dist in f.resolve().parents:
                return FileResponse(f)
            if path.startswith("api/"):
                raise HTTPException(404)
            return FileResponse(Path(dist / "index.html"))

    return app
