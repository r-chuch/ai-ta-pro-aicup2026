"""依設定建立 LLM provider。新增提供者：實作 LLMProvider，再到 BUILDERS 登記名稱。"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

from ai_ta.adapters.llm.fake import FakeProvider
from ai_ta.adapters.llm.ollama import OllamaProvider
from ai_ta.adapters.llm.openai_compat import OpenAICompatProvider
from ai_ta.config import LLMConfig
from ai_ta.ports.llm import LLMProvider


def _fake(c: LLMConfig, resolve: Callable[[str], Path]) -> LLMProvider:
    if c.fake_script:
        return FakeProvider.from_script_file(resolve(c.fake_script), model=c.model)
    return FakeProvider(model=c.model)


def _ollama(c: LLMConfig, _: Callable[[str], Path]) -> LLMProvider:
    return OllamaProvider(base_url=c.base_url, model=c.model, timeout_s=c.timeout_s,
                          connect_timeout_s=c.connect_timeout_s, default_extra=c.extra)


def _openai(c: LLMConfig, _: Callable[[str], Path]) -> LLMProvider:
    key = os.environ.get(c.api_key_env) if c.api_key_env else None
    return OpenAICompatProvider(base_url=c.base_url, model=c.model, api_key=key, timeout_s=c.timeout_s,
                                connect_timeout_s=c.connect_timeout_s)


BUILDERS: dict[str, Callable[[LLMConfig, Callable[[str], Path]], LLMProvider]] = {
    "fake": _fake, "ollama": _ollama, "openai_compat": _openai,
}


def build_provider(c: LLMConfig, resolve: Callable[[str], Path] = Path) -> LLMProvider:
    if c.provider not in BUILDERS:  # pragma: no cover - 設定檔已經檢查過
        raise ValueError(f"未知的 llm.provider：{c.provider}")
    return BUILDERS[c.provider](c, resolve)
