"""基準測試：題目集、執行、外部回覆、評分、報告。"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse

from ai_ta.api.deps import get_container
from ai_ta.api.schemas import CreateRun, ExecuteRun, ExternalReplyBody, ScoreBody
from ai_ta.benchmark.question_set import DIMENSIONS
from ai_ta.bootstrap import Container
from ai_ta.services.errors import to_user_error

router = APIRouter(prefix="/bench", tags=["bench"])
log = logging.getLogger("ai_ta.bench")
_jobs: dict[str, dict[str, Any]] = {}
_tasks: set[asyncio.Task[None]] = set()


@router.get("/dimensions")
def dimensions() -> dict[str, str]:
    return DIMENSIONS


@router.get("/questions")
def questions(c: Container = Depends(get_container)) -> list[dict[str, Any]]:
    return c.bench.questions()


@router.post("/questions/sync")
def sync_questions(c: Container = Depends(get_container)) -> dict[str, Any]:
    return c.bench.sync_questions()


@router.get("/runs")
def runs(c: Container = Depends(get_container)) -> list[dict[str, Any]]:
    return [{**r.model_dump(mode="json"), "job": _jobs.get(r.id)} for r in c.bench_repo.list_runs()]


@router.post("/runs")
def create_run(body: CreateRun, c: Container = Depends(get_container)) -> dict[str, Any]:
    return c.bench.create_run(body.label).model_dump(mode="json")


@router.post("/runs/{run_id}/execute")
async def execute(run_id: str, body: ExecuteRun, c: Container = Depends(get_container)) -> dict[str, Any]:
    """TA 端自動跑完三層（背景工作）。用 GET /bench/runs 查進度。"""
    c.bench_repo.get_run(run_id)
    if _jobs.get(run_id, {}).get("state") == "running":
        return _jobs[run_id]
    _jobs[run_id] = {"state": "running", "replies": 0, "error": None}

    async def _run() -> None:
        try:
            replies = await c.bench.run_ta(run_id, body.question_ids)
            _jobs[run_id] = {"state": "done", "replies": len(replies), "error": None}
        except Exception as e:
            err = to_user_error(e)
            log.exception("bench run failed")
            _jobs[run_id] = {"state": "error", "replies": 0, "error": f"{err.message} {err.hint}".strip()}

    task = asyncio.create_task(_run())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return _jobs[run_id]


@router.get("/replies")
def replies(question_id: str | None = None, run_id: str | None = None,
            c: Container = Depends(get_container)) -> list[dict[str, Any]]:
    scores = c.bench_repo.list_scores()
    out = []
    for r in c.bench_repo.list_replies(run_id=run_id, question_id=question_id):
        out.append({**r.model_dump(mode="json"),
                    "scores": {s.dimension: s.model_dump(mode="json") for s in scores if s.reply_id == r.id}})
    return out


@router.post("/replies")
def add_reply(body: ExternalReplyBody, c: Container = Depends(get_container)) -> dict[str, Any]:
    return c.bench.add_external(question_id=body.question_id, source=body.source, model_label=body.model_label,
                                text=body.text, question_text_used=body.question_text_used, origin=body.origin,
                                run_id=body.run_id).model_dump(mode="json")


@router.put("/scores")
def put_score(body: ScoreBody, c: Container = Depends(get_container)) -> dict[str, Any]:
    return c.bench.score(**body.model_dump()).model_dump(mode="json")


@router.get("/report", response_class=PlainTextResponse)
def report(run: str | None = None, c: Container = Depends(get_container)) -> str:
    md, _ = c.bench.report(run_id=run, write=True)
    return md
