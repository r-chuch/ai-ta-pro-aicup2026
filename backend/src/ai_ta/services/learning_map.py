"""LearningMapService：路線圖、便利貼牆、引導式複習。"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from ai_ta.agent.signals.topic_matcher import TopicMatcher
from ai_ta.domain import (
    NOTE_LABELS,
    STATUS_LABELS,
    Note,
    NoteSource,
    NoteType,
    Phase,
    TopicCatalog,
)
from ai_ta.domain.errors import ValidationError
from ai_ta.learning.brief import LearningReader
from ai_ta.learning.notebook import Notebook
from ai_ta.learning.progress import TopicProgress
from ai_ta.ports.repositories import LearningRepository, ThreadRepository

REVIEW_MIN_SIMILARITY = 0.62


class LearningMapService:
    def __init__(self, *, repo: LearningRepository, threads: ThreadRepository, catalog: TopicCatalog,
                 reader: LearningReader, notebook: Notebook, matcher: TopicMatcher, user_id: str) -> None:
        self.repo = repo
        self.threads = threads
        self.catalog = catalog
        self.reader = reader
        self.notebook = notebook
        self.matcher = matcher
        self.user_id = user_id

    @staticmethod
    def _progress_json(p: TopicProgress) -> dict[str, Any]:
        return {"status": p.status.value, "status_label": STATUS_LABELS[p.status], "counts": p.counts,
                "max_tier": p.max_tier, "open_threads": len(p.open_threads), "last_at": p.last_at}

    def overview(self) -> dict[str, Any]:
        """整張路線圖：五個階段、20 個主題的狀態，以及主題之間由便利貼連起來的關係。"""
        progress = self.reader.progress()
        notes = {n.id: n for n in self.repo.list_notes(user_id=self.user_id)}
        related: dict[tuple[str, str], int] = {}
        for link in self.repo.list_links():
            a, b = notes.get(link.from_id), notes.get(link.to_id)
            if a and b and a.topic_id != b.topic_id:
                key = (min(a.topic_id, b.topic_id), max(a.topic_id, b.topic_id))
                related[key] = related.get(key, 0) + 1
        recent = max((t.id for t in self.catalog if progress[t.id].last_at),
                     key=lambda i: str(progress[i].last_at), default=None)
        return {
            "phases": [{"id": p.value, "label": p.label} for p in Phase],
            "topics": [{"id": t.id, "title": t.title, "phase": t.phase.value, "order": t.order,
                        "neighbors": sorted(t.neighbors), **self._progress_json(progress[t.id])}
                       for t in self.catalog],
            "related": [{"from": a, "to": b, "count": n} for (a, b), n in related.items()],
            "statuses": [{"id": s.value, "label": label} for s, label in STATUS_LABELS.items()],
            "recent_topic": recent,
        }

    def topic(self, topic_id: str) -> dict[str, Any]:
        t = self.catalog.get(topic_id)
        notes = self.repo.list_notes(user_id=self.user_id, topic_id=topic_id, include_hidden=True)
        everything = {n.id: n for n in self.repo.list_notes(user_id=self.user_id, include_hidden=True)}
        ids = {n.id for n in notes}
        next_links, related = [], []
        for link in self.repo.list_links():
            if link.from_id in ids and link.to_id in ids:
                next_links.append({"from": link.from_id, "to": link.to_id, "type": link.type.value})
            elif link.from_id in ids or link.to_id in ids:
                here, there = (link.from_id, link.to_id) if link.from_id in ids else (link.to_id, link.from_id)
                other = everything.get(there)
                if other and not other.hidden:
                    related.append({"note_id": here, "other": self.note_json(other),
                                    "other_topic": self.catalog.get(other.topic_id).title})
        return {
            "id": t.id, "title": t.title, "phase": t.phase.value, "phase_label": t.phase.label,
            "look_at": t.look_at, "ask": t.ask, "neighbors": [{"id": n, "title": self.catalog.get(n).title}
                                                              for n in sorted(t.neighbors)],
            **self._progress_json(self.reader.progress()[topic_id]),
            "notes": [self.note_json(n) for n in notes], "links": next_links, "related": related,
        }

    @staticmethod
    def note_json(n: Note) -> dict[str, Any]:
        return {**asdict(n), "type_label": NOTE_LABELS[n.type]}

    # ---- 便利貼 ----

    def add_note(self, topic_id: str, type: NoteType, text: str, *, x: float | None = None,
                 y: float | None = None) -> Note:
        if type is NoteType.HINT:
            raise ValidationError("提示只能由助教加上；你可以選疑惑、想法、嘗試或反思")
        return self.notebook.add(topic_id, type, text, source=NoteSource.STUDENT, x=x, y=y)

    def update_note(self, note_id: str, **changes: Any) -> Note:
        return self.notebook.update(note_id, **changes)

    # ---- 引導式複習 ----

    async def review(self, topic_id: str, text: str) -> dict[str, Any]:
        """學生寫下重點，和複習重點逐項比對。沒提到的只問問題，不直接說答案。"""
        t = self.catalog.get(topic_id)
        note = self.notebook.add(topic_id, NoteType.REFLECTION, text, source=NoteSource.STUDENT)
        parts = [p for p in (s.strip() for s in note.text.replace("；", "。").split("。")) if p] or [note.text]
        covered: list[str] = []
        missing: list[str] = []
        for point in t.review_points:
            best = max([await self.matcher.similarity(p, point) for p in [note.text, *parts]])
            (covered if best >= REVIEW_MIN_SIMILARITY else missing).append(point)
        ask = (f"還沒提到的是：{missing[0]}。用自己的話說說看？" if missing
               else "重點都提到了。你會怎麼把它用在目前的做法？")
        return {"note": self.note_json(note), "covered": covered, "missing": missing, "ask": ask}
