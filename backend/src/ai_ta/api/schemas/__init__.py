"""API 請求／回應模型。回應盡量直接用 domain／ports 的模型，前端型別由 OpenAPI 產生。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from ai_ta.adapters.llm.registry import Role
from ai_ta.domain import NoteType, Phase
from ai_ta.domain.notes import NOTE_MAX_CHARS


class CreateSession(BaseModel):
    title: str = ""
    phase: Phase = Phase.TASK


class PatchSession(BaseModel):
    phase: Phase | None = None
    archived: bool | None = None
    title: str | None = None


class MessageBody(BaseModel):
    """新版對話：只有一個輸入框。沒有 session_id 就開新的對話。"""

    text: str = Field(min_length=1, max_length=4000)
    session_id: str | None = None
    trace: bool = False


class TraceBody(BaseModel):
    trace: bool = False


class NoteBody(BaseModel):
    topic_id: str
    type: NoteType
    text: str = Field(min_length=1, max_length=NOTE_MAX_CHARS)
    x: float | None = None
    y: float | None = None


class NotePatch(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=NOTE_MAX_CHARS)
    type: NoteType | None = None
    topic_id: str | None = None
    x: float | None = None
    y: float | None = None
    hidden: bool | None = None


class ReviewBody(BaseModel):
    text: str = Field(min_length=1, max_length=NOTE_MAX_CHARS)


class RolesBody(BaseModel):
    roles: dict[Role, str] = Field(min_length=1)


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    thinking: str = Field(default="", max_length=4000)
    phase: Phase | None = None
    trace: bool = False


class FollowupBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    thinking: str = Field(default="", max_length=4000)
    phase: Phase | None = None
    trace: bool = False


class MoreHintsBody(BaseModel):
    thinking: str = Field(default="", max_length=4000)
    trace: bool = False


class CloseBody(BaseModel):
    resolved: bool
    note: str = ""


class FeedbackBody(BaseModel):
    rating: Literal[1, -1]
    comment: str = ""


class ReindexBody(BaseModel):
    full: bool = False


class CreateRun(BaseModel):
    label: str = ""


class ExecuteRun(BaseModel):
    question_ids: list[str] | None = None


class ExternalReplyBody(BaseModel):
    question_id: str
    source: Literal["gpt", "claude", "other"]
    model_label: str
    text: str
    question_text_used: str
    origin: Literal["paste", "import"] = "paste"
    run_id: str | None = None


class ScoreBody(BaseModel):
    reply_id: str
    dimension: str
    score: int = Field(ge=1, le=5)
    evidence_quote: str
    evidence_turn_id: str | None = None
    note: str = ""
    weakness_tags: list[str] = Field(default_factory=list)


class ReflectionBody(BaseModel):
    text: str
    linked_turn_ids: list[str] = Field(default_factory=list)


class SettingsBody(BaseModel):
    changes: dict[str, str | int | float | bool]
