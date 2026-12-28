"""學習地圖：便利貼、便利貼之間的關係、主題狀態。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class NoteType(StrEnum):
    QUESTION = "question"
    IDEA = "idea"
    ATTEMPT = "attempt"
    HINT = "hint"
    REFLECTION = "reflection"


NOTE_LABELS: dict[NoteType, str] = {
    NoteType.QUESTION: "疑惑",
    NoteType.IDEA: "想法",
    NoteType.ATTEMPT: "嘗試",
    NoteType.HINT: "提示",
    NoteType.REFLECTION: "反思",
}

NOTE_MAX_CHARS = 500


class NoteSource(StrEnum):
    AUTO = "auto"  # 對話中自動記錄
    STUDENT = "student"  # 學生自己寫的


class LinkType(StrEnum):
    NEXT = "next"  # 同一題的先後
    RELATED = "related"  # 和其他主題有關


class TopicStatus(StrEnum):
    NOT_STARTED = "not_started"
    EXPLORING = "exploring"
    NEEDS_HELP = "needs_help"
    RESOLVED = "resolved"
    REFLECTED = "reflected"


STATUS_LABELS: dict[TopicStatus, str] = {
    TopicStatus.NOT_STARTED: "未開始",
    TopicStatus.EXPLORING: "探索中",
    TopicStatus.NEEDS_HELP: "需要協助",
    TopicStatus.RESOLVED: "已解決",
    TopicStatus.REFLECTED: "已反思",
}


@dataclass(frozen=True)
class Note:
    id: str
    user_id: str
    topic_id: str
    type: NoteType
    text: str
    source: NoteSource
    created_at: datetime
    updated_at: datetime
    tier: int | None = None  # 提示的層級；直接回答事實時為 None
    session_id: str | None = None
    thread_id: str | None = None
    turn_id: str | None = None
    x: float | None = None
    y: float | None = None
    hidden: bool = False
    edited: bool = False


@dataclass(frozen=True)
class NoteLink:
    from_id: str
    to_id: str
    type: LinkType = LinkType.NEXT
