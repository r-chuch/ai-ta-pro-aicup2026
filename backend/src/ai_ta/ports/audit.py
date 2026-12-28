"""稽核紀錄介面：只能新增、以雜湊鏈串接。"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field


class AuditEventType(StrEnum):
    SESSION_STARTED = "session_started"
    SESSION_ARCHIVED = "session_archived"
    PHASE_CHANGED = "phase_changed"
    THREAD_OPENED = "thread_opened"
    USER_MESSAGE = "user_message"
    TIER_CHANGED = "tier_changed"
    RETRIEVAL = "retrieval"
    LLM_ATTEMPT = "llm_attempt"
    OUTPUT_CHECK = "output_check"
    ASSISTANT_REPLY = "assistant_reply"
    THREAD_CLOSED = "thread_closed"
    FEEDBACK = "feedback"
    CONFIG_CHANGED = "config_changed"
    REFLECTION_SAVED = "reflection_saved"
    EXPORT_CREATED = "export_created"
    BENCH_REPLY_ADDED = "bench_reply_added"
    BENCH_SCORE_SAVED = "bench_score_saved"
    TURN_FAILED = "turn_failed"
    # 期末專題新增
    STUDENT_SIGNALS = "student_signals"
    NOTE_ADDED = "note_added"
    NOTE_UPDATED = "note_updated"
    MODEL_SWITCHED = "model_switched"
    TOPIC_CORRECTED = "topic_corrected"


GENESIS_HASH = "0" * 64


class AuditEvent(BaseModel):
    seq: int
    ts: datetime
    type: str
    session_id: str | None = None
    thread_id: str | None = None
    turn_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    prev_hash: str
    hash: str


class AuditFilter(BaseModel):
    session_id: str | None = None
    thread_id: str | None = None
    types: list[str] | None = None
    since_seq: int | None = None


@runtime_checkable
class AuditLog(Protocol):
    def append(
        self,
        type: str,
        payload: dict[str, Any] | None = None,
        *,
        session_id: str | None = None,
        thread_id: str | None = None,
        turn_id: str | None = None,
    ) -> AuditEvent: ...

    def iter_events(self, flt: AuditFilter | None = None) -> Iterator[AuditEvent]: ...

    def head(self) -> AuditEvent | None: ...

    def count(self) -> int: ...
