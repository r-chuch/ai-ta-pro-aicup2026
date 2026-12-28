"""領域模型（純 Python，不依賴任何框架）。

- Session：一個工作階段，可以有多個問題串。只能封存，不能刪除。
- QuestionThread：從「新問題」到下一次「新問題」之間的對話。層級綁在問題串上。
- Turn：學生送出一次訊息，TA 回覆一次。建立後不能修改。
- Attempt：同一輪裡 LLM 的一次生成。被輸出檢查擋下時會產生下一次嘗試。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from typing import Any

from ai_ta.domain.errors import ThreadClosedError
from ai_ta.domain.phases import Phase
from ai_ta.domain.tiers import HintTier


def new_id() -> str:
    return uuid.uuid4().hex


class ThreadStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"
    ABANDONED = "abandoned"


class TurnKind(StrEnum):
    ASK = "ask"
    FOLLOWUP = "followup"
    MORE_HINTS = "more_hints"


@dataclass
class Session:
    id: str
    user_id: str
    title: str
    current_phase: Phase
    created_at: datetime
    archived: bool = False


@dataclass
class QuestionThread:
    id: str
    session_id: str
    phase: Phase
    title: str
    opened_at: datetime
    status: ThreadStatus = ThreadStatus.OPEN
    current_tier: HintTier = HintTier.DIRECTION
    closed_at: datetime | None = None

    @property
    def is_open(self) -> bool:
        return self.status is ThreadStatus.OPEN

    def ensure_open(self) -> None:
        if not self.is_open:
            raise ThreadClosedError(self.id)

    def with_tier(self, tier: HintTier) -> QuestionThread:
        self.ensure_open()
        return replace(self, current_tier=tier)

    def closed(self, *, resolved: bool, now: datetime) -> QuestionThread:
        self.ensure_open()
        status = ThreadStatus.RESOLVED if resolved else ThreadStatus.ABANDONED
        return replace(self, status=status, closed_at=now)


@dataclass(frozen=True)
class RetrievedRef:
    """一輪對話引用的檢索片段（只存 id 與分數，內容可由 chunk id 查回）。"""

    chunk_id: str
    score: float
    rank: int
    doc_title: str = ""
    section_path: str = ""


@dataclass(frozen=True)
class Attempt:
    seq: int
    draft: str
    passed: bool
    violations: tuple[str, ...]
    temperature: float
    latency_ms: int
    finish_reason: str
    aborted_early: bool = False
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


@dataclass(frozen=True)
class Turn:
    id: str
    thread_id: str
    session_id: str
    seq: int
    kind: TurnKind
    phase: Phase
    tier: HintTier
    user_text: str
    user_thinking: str
    assistant_text: str
    check_passed: bool
    attempt_count: int
    rewritten: bool
    gated: bool
    prompt_version: str
    model: str
    params: dict[str, Any]
    latency_ms: int
    created_at: datetime
    retrieved: tuple[RetrievedRef, ...] = ()
    fallback_used: bool = False
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    attempts: tuple[Attempt, ...] = field(default=())

    @property
    def gate(self) -> str | None:
        """直接回覆這一輪的閘門：thinking（請先寫想法）／integrity（違反競賽規則）；沒有被擋為 None。

        閘門回合的 params 記的是閘門資訊（沒有生成參數）；舊紀錄是空的，當時只有 thinking 閘門。
        """
        if not self.gated:
            return None
        return str((self.params or {}).get("gate") or "thinking")
