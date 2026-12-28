"""主題狀態（docs/實作計畫.md 第 8.3 節）：由程式依紀錄計算，不由模型猜測。"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from ai_ta.domain import Note, NoteType, QuestionThread, ThreadState, ThreadStatus, TopicCatalog, TopicStatus


@dataclass(frozen=True)
class TopicProgress:
    topic_id: str
    status: TopicStatus = TopicStatus.NOT_STARTED
    counts: dict[str, int] = field(default_factory=dict)
    max_tier: int = 0
    open_threads: tuple[str, ...] = ()
    last_at: datetime | None = None


def topic_progress(topic_id: str, notes: Sequence[Note],
                   threads: Sequence[tuple[QuestionThread, ThreadState]]) -> TopicProgress:
    guide = [(t, s) for t, s in threads if s.kind == "guide"]
    opened = [(t, s) for t, s in guide if t.status is ThreadStatus.OPEN]
    resolved = any(t.status is ThreadStatus.RESOLVED for t, _ in guide)
    if any(s.needs_help for _, s in opened):
        status = TopicStatus.NEEDS_HELP
    elif opened:
        status = TopicStatus.EXPLORING
    elif resolved:
        reflected = any(n.type is NoteType.REFLECTION for n in notes)
        status = TopicStatus.REFLECTED if reflected else TopicStatus.RESOLVED
    elif notes:
        status = TopicStatus.EXPLORING
    else:
        status = TopicStatus.NOT_STARTED
    counts = Counter(n.type.value for n in notes)
    return TopicProgress(
        topic_id=topic_id, status=status, counts={t.value: counts.get(t.value, 0) for t in NoteType},
        max_tier=max((n.tier or 0 for n in notes), default=0), open_threads=tuple(t.id for t, _ in opened),
        last_at=max((n.updated_at for n in notes), default=None),
    )


def all_progress(catalog: TopicCatalog, notes: Iterable[Note], threads: Iterable[QuestionThread],
                 states: Iterable[ThreadState]) -> dict[str, TopicProgress]:
    by_id = {t.id: t for t in threads}
    pairs: dict[str, list[tuple[QuestionThread, ThreadState]]] = {}
    for s in states:
        if s.topic_id and s.thread_id in by_id:
            pairs.setdefault(s.topic_id, []).append((by_id[s.thread_id], s))
    grouped: dict[str, list[Note]] = {}
    for n in notes:
        grouped.setdefault(n.topic_id, []).append(n)
    return {t.id: topic_progress(t.id, grouped.get(t.id, []), pairs.get(t.id, [])) for t in catalog}
