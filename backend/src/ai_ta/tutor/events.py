"""EventSink：pipeline 送出 SSE 事件的出口。稽核事件直接寫 AuditLog。

SSE 事件：status、sources、message、trace、done、error。
**回覆通過輸出檢查後才送出 message**，草稿只會出現在 trace（開發者追蹤面板）與稽核紀錄裡。
"""

from __future__ import annotations

from typing import Any, Literal, Protocol

StatusPhase = Literal["queued", "retrieving", "generating", "checking", "rewriting"]


class EventSink(Protocol):
    async def emit(self, event: str, data: dict[str, Any]) -> None: ...


class NullSink:
    async def emit(self, event: str, data: dict[str, Any]) -> None:
        return None


class RecordingSink:
    """測試用：把事件依序記下來。"""

    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    async def emit(self, event: str, data: dict[str, Any]) -> None:
        self.events.append((event, data))

    def names(self) -> list[str]:
        return [e for e, _ in self.events]

    def of(self, name: str) -> list[dict[str, Any]]:
        return [d for e, d in self.events if e == name]


async def status(sink: EventSink, phase: StatusPhase, **extra: Any) -> None:
    await sink.emit("status", {"phase": phase, **extra})
