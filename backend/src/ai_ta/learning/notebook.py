"""便利貼的新增與修改。每次變更都寫進雜湊鏈稽核紀錄。"""

from __future__ import annotations

from dataclasses import replace

from ai_ta.domain import LinkType, Note, NoteLink, NoteSource, NoteType, TopicCatalog, new_id
from ai_ta.domain.errors import ValidationError
from ai_ta.domain.notes import NOTE_MAX_CHARS
from ai_ta.ports.audit import AuditEventType, AuditLog
from ai_ta.ports.clock import Clock
from ai_ta.ports.repositories import LearningRepository


class Notebook:
    def __init__(self, repo: LearningRepository, audit: AuditLog, clock: Clock, catalog: TopicCatalog,
                 user_id: str) -> None:
        self.repo = repo
        self.audit = audit
        self.clock = clock
        self.catalog = catalog
        self.user_id = user_id

    def add(self, topic_id: str, type: NoteType, text: str, *, source: NoteSource, tier: int | None = None,
            session_id: str | None = None, thread_id: str | None = None, turn_id: str | None = None,
            x: float | None = None, y: float | None = None) -> Note:
        self.catalog.get(topic_id)  # 不存在就丟 NotFoundError
        now = self.clock.now()
        note = Note(id=new_id(), user_id=self.user_id, topic_id=topic_id, type=type, text=self._text(text),
                    source=source, created_at=now, updated_at=now, tier=tier, session_id=session_id,
                    thread_id=thread_id, turn_id=turn_id, x=x, y=y)
        self.repo.add_note(note)
        self.audit.append(AuditEventType.NOTE_ADDED,
                          {"note_id": note.id, "topic": topic_id, "type": type.value, "source": source.value,
                           "tier": tier, "text": note.text},
                          session_id=session_id, thread_id=thread_id, turn_id=turn_id)
        return note

    def update(self, note_id: str, *, text: str | None = None, type: NoteType | None = None,
               topic_id: str | None = None, x: float | None = None, y: float | None = None,
               hidden: bool | None = None) -> Note:
        old = self.repo.get_note(note_id)
        new = old
        if text is not None and self._text(text) != old.text:
            new = replace(new, text=self._text(text), edited=True)
        if type is not None and type is not old.type:
            if NoteType.HINT in (type, old.type):
                raise ValidationError("助教的提示不能改種類，也不能把其他便利貼改成提示")
            new = replace(new, type=type)
        if topic_id is not None and topic_id != old.topic_id:
            self.catalog.get(topic_id)
            new = replace(new, topic_id=topic_id, x=None, y=None)  # 換了主題，位置重新排
        if x is not None and y is not None:
            new = replace(new, x=x, y=y)
        if hidden is not None:
            new = replace(new, hidden=hidden)
        if new == old:
            return old
        new = replace(new, updated_at=self.clock.now())
        self.repo.update_note(new)
        changed = {k: [getattr(old, k), getattr(new, k)] for k in ("text", "type", "topic_id", "x", "y", "hidden")
                   if getattr(old, k) != getattr(new, k)}
        self.audit.append(AuditEventType.NOTE_UPDATED, {"note_id": note_id, "changes": changed},
                          session_id=old.session_id, thread_id=old.thread_id, turn_id=old.turn_id)
        return new

    def link(self, a: Note, b: Note, type: LinkType) -> None:
        if a.id != b.id:
            self.repo.add_link(NoteLink(a.id, b.id, type))

    @staticmethod
    def _text(text: str) -> str:
        t = text.strip()
        if not t:
            raise ValidationError("便利貼不能是空的")
        if len(t) > NOTE_MAX_CHARS:
            raise ValidationError(f"便利貼最多 {NOTE_MAX_CHARS} 字，目前 {len(t)} 字")
        return t
