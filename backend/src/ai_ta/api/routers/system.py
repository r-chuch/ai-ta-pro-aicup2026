"""系統：健康檢查、模型清單、執行期設定、儀表板。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from ai_ta.api.deps import get_container
from ai_ta.api.schemas import RolesBody, SettingsBody
from ai_ta.bootstrap import Container
from ai_ta.ports.llm import LLMError

router = APIRouter(tags=["system"])


@router.get("/health")
async def health(deep: bool = True, c: Container = Depends(get_container)) -> dict[str, Any]:
    return await c.health(deep=deep)


@router.get("/models")
async def models(c: Container = Depends(get_container)) -> dict[str, Any]:
    try:
        ms = await c.llm.list_models()
    except LLMError as e:
        raise HTTPException(503, {"code": e.code, "message": str(e), "hint": e.hint}) from e
    return {"current": c.llm.model, "provider": c.settings.llm.provider, "models": [m.model_dump() for m in ms],
            **c.registry.describe()}


@router.get("/models/roles")
def model_roles(c: Container = Depends(get_container)) -> dict[str, Any]:
    """可以切換的模型與目前的分配（不連線檢查，模型離線時也能看）。"""
    return c.registry.describe()


@router.put("/models/roles")
async def switch_models(body: RolesBody, c: Container = Depends(get_container)) -> dict[str, Any]:
    """切換模型。新模型不能用時回傳錯誤，維持原本的設定。"""
    changed = await c.switch_models(body.roles)
    return {"changed": changed, **c.registry.describe()}


@router.get("/settings")
def get_settings(c: Container = Depends(get_container)) -> dict[str, Any]:
    return c.runtime_settings()


@router.put("/settings")
def put_settings(body: SettingsBody, c: Container = Depends(get_container)) -> dict[str, Any]:
    try:
        diff = c.update_runtime(body.changes)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(400, {"code": "invalid_settings", "message": str(e)}) from e
    return {"changed": diff, "settings": c.runtime_settings()}


@router.get("/dashboard")
def dashboard(c: Container = Depends(get_container)) -> dict[str, Any]:
    return c.dashboard.summary()
