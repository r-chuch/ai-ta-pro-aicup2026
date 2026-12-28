"""工具的共同介面。每一輪開一個 ToolSession，限制呼叫次數並留下紀錄。"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass, field
from typing import Any

from ai_ta.ports.llm import ToolSpec


class ToolLimitError(RuntimeError):
    """這一輪的工具呼叫次數已經用完，或技能沒有權限使用這個工具。"""


@dataclass(frozen=True)
class Tool:
    spec: ToolSpec
    run: Callable[..., Awaitable[Any]]
    describe: Callable[[Any], str] = lambda _: ""  # 結果摘要，寫進紀錄

    @property
    def name(self) -> str:
        return self.spec.name


@dataclass
class ToolSession:
    tools: dict[str, Tool]
    max_calls: int
    allowed: frozenset[str]
    log: list[dict[str, Any]] = field(default_factory=list)

    async def call(self, name: str, /, **args: Any) -> Any:
        if name not in self.allowed or name not in self.tools:
            raise ToolLimitError(f"這個技能不能使用工具 {name}")
        if len(self.log) >= self.max_calls:
            raise ToolLimitError(f"每一輪最多呼叫 {self.max_calls} 次工具")
        t0 = time.perf_counter()
        tool = self.tools[name]
        entry: dict[str, Any] = {"tool": name, "args": {k: str(v)[:120] for k, v in args.items() if v is not None}}
        self.log.append(entry)
        result = await tool.run(**args)
        entry |= {"result": tool.describe(result), "ms": int((time.perf_counter() - t0) * 1000)}
        return result

    def can(self, name: str) -> bool:
        return name in self.allowed and name in self.tools and len(self.log) < self.max_calls


class Toolbox:
    def __init__(self, tools: Collection[Tool]) -> None:
        self.tools = {t.name: t for t in tools}

    def session(self, allowed: Collection[str], *, max_calls: int = 3) -> ToolSession:
        return ToolSession(self.tools, max_calls, frozenset(allowed))

    def specs(self, names: Collection[str]) -> list[ToolSpec]:
        return [self.tools[n].spec for n in names if n in self.tools]
