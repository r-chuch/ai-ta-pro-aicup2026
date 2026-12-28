"""自動貼便利貼（docs/實作計畫.md 第 8.2 節）：疑惑、想法、嘗試保存學生原話，提示只存一句話並標示層級。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

from ai_ta.domain import Effort, LinkType, Note, NoteSource, NoteType, Turn, TurnSignals
from ai_ta.domain.notes import NOTE_MAX_CHARS
from ai_ta.learning.notebook import Notebook

Embed = Callable[[Sequence[str]], Awaitable[Any]]  # 回傳單位向量矩陣，或 None（沒有嵌入模型）


@dataclass(frozen=True)
class TurnNotes:
    """這一輪要貼的內容，由對話流程整理好傳進來。"""

    topic_id: str
    question: str = ""  # 新問題，或說得出內容的「還不懂的地方」
    hint: str = ""
    hint_tier: int | None = None
    reflection: str = ""


class LearningRecorder:
    def __init__(self, notebook: Notebook, embed: Embed | None = None, *, related_min_similarity: float = 0.6) -> None:
        self.notebook = notebook
        self.embed = embed
        self.related_min = related_min_similarity

    async def record(self, content: TurnNotes, signals: TurnSignals, turn: Turn, *,
                     resumed_from: str | None = None) -> list[Note]:
        repo, user = self.notebook.repo, self.notebook.user_id
        earlier = repo.list_notes(user_id=user, thread_id=turn.thread_id)
        if not earlier and resumed_from:
            earlier = repo.list_notes(user_id=user, thread_id=resumed_from)
        ids: dict[str, Any] = {"source": NoteSource.AUTO, "session_id": turn.session_id,
                               "thread_id": turn.thread_id, "turn_id": turn.id}
        added: list[Note] = []

        def add(type: NoteType, text: str, tier: int | None = None) -> None:
            added.append(self.notebook.add(content.topic_id, type, _clip(text), tier=tier, **ids))

        if content.question:
            add(NoteType.QUESTION, content.question)
        if signals.effort is not Effort.NONE and signals.effort_new and signals.effort_quote != content.question:
            add(NoteType.IDEA if signals.effort is Effort.IDEA else NoteType.ATTEMPT, signals.effort_quote)
        if content.reflection:
            add(NoteType.REFLECTION, content.reflection)
        if content.hint and not any(n.type is NoteType.HINT and n.text == _clip(content.hint) for n in earlier):
            add(NoteType.HINT, content.hint, content.hint_tier)

        prev = earlier[-1] if earlier else None
        for note in added:
            if prev is not None:
                self.notebook.link(prev, note, LinkType.NEXT)
            prev = note
        await self._link_related([n for n in added if n.type is not NoteType.HINT])
        return added

    async def _link_related(self, notes: list[Note]) -> None:
        """和其他主題的便利貼內容相近時連起來；每張最多連一條，只連最像的。"""
        if self.embed is None or not notes:
            return
        repo = self.notebook.repo
        topic = self.notebook.catalog
        others = [n for n in repo.list_notes(user_id=self.notebook.user_id)
                  if n.type is not NoteType.HINT and n.topic_id != notes[0].topic_id][-200:]
        if not others:
            return
        vecs = await self.embed([n.text for n in [*notes, *others]])
        if vecs is None:
            return
        sims = vecs[: len(notes)] @ vecs[len(notes):].T
        for i, note in enumerate(notes):
            j = int(sims[i].argmax())
            if float(sims[i][j]) >= self.related_min and topic.find(others[j].topic_id):
                self.notebook.link(others[j], note, LinkType.RELATED)


def _clip(text: str) -> str:
    t = " ".join(text.split())
    return t if len(t) <= NOTE_MAX_CHARS else t[: NOTE_MAX_CHARS - 1] + "…"
