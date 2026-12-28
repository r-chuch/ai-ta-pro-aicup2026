"""模型切換（docs/實作計畫.md 第 10 節）：configs/models.yaml 列出可用的模型，依工作分配。

- 角色：tutor 寫回覆、analyzer 判讀學生、judge 評審。可以只換其中一個。
- 切換前先檢查模型能不能用，失敗就維持原設定；進行中的回覆仍用原本的模型完成。
- 全部模型共用同一個並行限制，因為只有一張顯示卡。
- llm.provider／llm.model（環境變數、設定頁）和 models.yaml 不同時，以 llm.* 為準，自動加一個「自訂」模型。
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, Field

from ai_ta.adapters.llm.decorators import ConcurrencyLimitedProvider, RetryingProvider, TracingProvider
from ai_ta.adapters.llm.factory import build_provider
from ai_ta.config import LLMConfig
from ai_ta.ports.llm import LLMError, LLMProvider

Role = Literal["tutor", "analyzer", "judge"]
ROLES: tuple[Role, ...] = ("tutor", "analyzer", "judge")
ROLE_LABELS: dict[Role, str] = {"tutor": "寫回覆", "analyzer": "判讀學生", "judge": "輸出檢查"}
CUSTOM = "custom"
_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", ""})


class ModelProfile(BaseModel):
    label: str = ""
    provider: Literal["ollama", "openai_compat", "fake"] = "ollama"
    model: str
    base_url: str | None = None  # 沒有寫就沿用 llm.base_url
    api_key_env: str | None = None  # 金鑰只放環境變數
    supports_tools: bool = False  # 決定用哪一種規劃器
    extra: dict[str, Any] | None = None  # 沒有寫就沿用 llm.extra


class ModelsFile(BaseModel):
    profiles: dict[str, ModelProfile] = Field(default_factory=dict)
    roles: dict[Role, str] = Field(default_factory=dict)


class ModelSwitchError(LLMError):
    code = "model_switch_failed"


def load_models_file(path: Path) -> ModelsFile:
    if not path.is_file():
        return ModelsFile()
    data = ModelsFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    unknown = {r: p for r, p in data.roles.items() if p not in data.profiles}
    if unknown:
        raise ValueError(f"{path.name} 的 roles 指到不存在的 profile：{unknown}")
    return data


class ModelRegistry:
    def __init__(self, settings: LLMConfig, models: ModelsFile | None = None, *,
                 resolve: Callable[[str], Path] = Path, fixed: LLMProvider | None = None) -> None:
        """fixed：測試時注入的 provider，所有角色都用它。"""
        self._base = settings
        self._resolve = resolve
        self._sem = asyncio.Semaphore(max(1, settings.max_concurrency))
        self._built: dict[str, tuple[LLMProvider, ConcurrencyLimitedProvider | None]] = {}
        models = models or ModelsFile()
        self.profiles = dict(models.profiles)
        tutor = self.profiles.get(models.roles.get("tutor", ""))
        if fixed is not None:
            self.profiles = {CUSTOM: ModelProfile(label=fixed.model, provider="fake", model=fixed.model)}
            self._built[CUSTOM] = (fixed, None)
            self.roles: dict[Role, str] = dict.fromkeys(ROLES, CUSTOM)
        elif tutor and tutor.provider == settings.provider and tutor.model == settings.model:
            self.roles = {r: models.roles.get(r, models.roles["tutor"]) for r in ROLES}
        else:
            name = self._profile_for(settings)
            self.roles = dict.fromkeys(ROLES, name)

    # ---- 查詢 ----

    def get(self, role: Role) -> LLMProvider:
        return self._provider(self.roles[role])[0]

    def profile(self, role: Role) -> ModelProfile:
        return self.profiles[self.roles[role]]

    @property
    def busy(self) -> bool:
        return self._sem.locked()

    def is_remote(self, p: ModelProfile) -> bool:
        """對話會不會送到這台電腦以外的地方。"""
        host = urlsplit(p.base_url or self._base.base_url).hostname or ""
        return p.provider != "fake" and host not in _LOCAL_HOSTS

    def describe(self) -> dict[str, Any]:
        return {
            "profiles": [{"name": n, "label": p.label or p.model, "provider": p.provider, "model": p.model,
                          "supports_tools": p.supports_tools, "remote": self.is_remote(p)}
                         for n, p in self.profiles.items()],
            "roles": [{"role": r, "label": ROLE_LABELS[r], "profile": self.roles[r],
                       "model": self.profile(r).model} for r in ROLES],
        }

    # ---- 切換 ----

    async def switch(self, changes: dict[Role, str]) -> dict[Role, tuple[str, str]]:
        """全部檢查通過才套用。回傳 {角色: (原本, 新的)}。"""
        unknown = [p for p in changes.values() if p not in self.profiles]
        if unknown:
            raise ValueError(f"沒有這個模型設定：{unknown[0]}")
        for name in dict.fromkeys(changes.values()):
            health = await self._provider(name)[0].health()
            if not health.ok:
                p = self.profiles[name]
                err = ModelSwitchError(f"模型 {p.label or p.model} 目前不能用，維持原本的設定。{health.detail}")
                err.hint = f"ollama pull {p.model}" if p.provider == "ollama" else "確認服務已啟動、金鑰環境變數已設定"
                raise err
        diff = {r: (self.roles[r], p) for r, p in changes.items() if self.roles[r] != p}
        self.roles = {**self.roles, **changes}
        return diff

    def use_settings(self, settings: LLMConfig) -> None:
        """設定頁直接改 llm.model 時：全部角色換成那個模型。"""
        self._base = settings
        self.roles = dict.fromkeys(ROLES, self._profile_for(settings))

    async def aclose(self) -> None:
        for provider, _ in self._built.values():
            close = getattr(provider, "aclose", None)
            if close is not None:
                await close()

    # ---- 內部 ----

    def _profile_for(self, s: LLMConfig) -> str:
        for name, p in self.profiles.items():
            if p.provider == s.provider and p.model == s.model and p.base_url in (None, s.base_url):
                return name
        self.profiles[CUSTOM] = ModelProfile(label=f"{s.model}（設定檔）", provider=s.provider, model=s.model,
                                             base_url=s.base_url, api_key_env=s.api_key_env)
        self._built.pop(CUSTOM, None)
        return CUSTOM

    def _provider(self, name: str) -> tuple[LLMProvider, ConcurrencyLimitedProvider | None]:
        if name not in self._built:
            p = self.profiles[name]
            c = self._base.model_copy(update={
                "provider": p.provider, "model": p.model, "base_url": p.base_url or self._base.base_url,
                "api_key_env": p.api_key_env, "extra": self._base.extra if p.extra is None else p.extra})
            limiter = ConcurrencyLimitedProvider(
                RetryingProvider(build_provider(c, self._resolve), attempts=c.retries + 1), semaphore=self._sem)
            self._built[name] = (TracingProvider(limiter), limiter)
        return self._built[name]
