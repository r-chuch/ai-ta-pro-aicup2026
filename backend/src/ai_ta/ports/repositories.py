"""資料儲存介面。實作在 adapters/storage/sqlite。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from ai_ta.domain import Note, NoteLink, Phase, QuestionThread, Session, SignalRecord, ThreadState, Turn

# ---- 對話 --------------------------------------------------------------------


class SessionRepository(Protocol):
    def add(self, session: Session) -> None: ...

    def get(self, session_id: str) -> Session: ...

    def list(self, *, include_archived: bool = False) -> list[Session]: ...

    def update(self, session: Session) -> None: ...


class ThreadRepository(Protocol):
    def add(self, thread: QuestionThread) -> None: ...

    def get(self, thread_id: str) -> QuestionThread: ...

    def list_by_session(self, session_id: str) -> list[QuestionThread]: ...

    def list_all(self) -> list[QuestionThread]: ...

    def update(self, thread: QuestionThread) -> None: ...


class TurnRepository(Protocol):
    """只能新增。"""

    def append(self, turn: Turn) -> None: ...

    def get(self, turn_id: str) -> Turn: ...

    def list_by_thread(self, thread_id: str) -> list[Turn]: ...

    def list_all(self, *, phase: Phase | None = None) -> list[Turn]: ...

    def next_seq(self, thread_id: str) -> int: ...


# ---- 反思 --------------------------------------------------------------------


class Reflection(BaseModel):
    id: str
    phase: Phase
    version: int
    text: str
    cjk_chars: int
    en_words: int
    linked_turn_ids: list[str] = Field(default_factory=list)
    created_at: datetime


class ReflectionRepository(Protocol):
    def add_version(self, reflection: Reflection) -> None: ...

    def latest(self, phase: Phase) -> Reflection | None: ...

    def versions(self, phase: Phase) -> list[Reflection]: ...


# ---- 基準測試 ----------------------------------------------------------------

ReplySource = Literal["ai_ta", "gpt", "claude", "other"]
ReplyOrigin = Literal["auto", "paste", "import", "api"]


class BenchQuestion(BaseModel):
    id: str
    phase: Phase
    text: str
    text_hash: str
    thinking: str = ""
    key_points: list[str] = Field(default_factory=list)


class BenchRun(BaseModel):
    id: str
    label: str = ""
    config_snapshot: dict[str, Any]
    created_at: datetime


class BenchReply(BaseModel):
    id: str
    run_id: str | None
    question_id: str
    question_text_hash: str
    source: ReplySource
    model_label: str
    tier: int | None = None
    text: str
    text_hash: str
    origin: ReplyOrigin
    captured_at: datetime
    turn_id: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)


class BenchScore(BaseModel):
    id: str
    reply_id: str
    dimension: str
    score: int
    evidence_quote: str
    evidence_turn_id: str | None = None
    note: str = ""
    weakness_tags: list[str] = Field(default_factory=list)
    updated_at: datetime


class BenchRepository(Protocol):
    def upsert_question(self, q: BenchQuestion) -> None: ...

    def get_question(self, qid: str) -> BenchQuestion: ...

    def list_questions(self) -> list[BenchQuestion]: ...

    def add_run(self, run: BenchRun) -> None: ...

    def list_runs(self) -> list[BenchRun]: ...

    def get_run(self, run_id: str) -> BenchRun: ...

    def add_reply(self, reply: BenchReply) -> None: ...

    def list_replies(self, *, run_id: str | None = None, question_id: str | None = None) -> list[BenchReply]: ...

    def get_reply(self, reply_id: str) -> BenchReply: ...

    def upsert_score(self, score: BenchScore) -> None: ...

    def list_scores(self, *, reply_ids: list[str] | None = None) -> list[BenchScore]: ...


# ---- 判讀與學習地圖 -----------------------------------------------------------


class LearningRepository(Protocol):
    # 每題的判斷狀態
    def get_state(self, thread_id: str) -> ThreadState | None: ...

    def save_state(self, state: ThreadState, now: datetime) -> None: ...

    def list_states(self) -> list[ThreadState]: ...

    # 每輪的判讀（只能新增）
    def add_signals(self, record: SignalRecord, now: datetime) -> None: ...

    def get_signals(self, turn_id: str) -> SignalRecord | None: ...

    def list_signals(self, thread_id: str) -> list[SignalRecord]: ...

    # 便利貼
    def add_note(self, note: Note) -> None: ...

    def update_note(self, note: Note) -> None: ...

    def get_note(self, note_id: str) -> Note: ...

    def list_notes(self, *, user_id: str, topic_id: str | None = None, thread_id: str | None = None,
                   turn_id: str | None = None, include_hidden: bool = False) -> list[Note]: ...

    def add_link(self, link: NoteLink) -> None: ...

    def list_links(self) -> list[NoteLink]: ...
