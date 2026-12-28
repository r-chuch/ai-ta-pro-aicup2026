"""SQLite 版的判讀與學習地圖儲存（資料表見 migrations/0002_learning_map.sql）。"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from ai_ta.adapters.storage.sqlite.db import iso, parse_dt
from ai_ta.adapters.storage.sqlite.repositories import _dumps, _Repo
from ai_ta.domain import (
    LinkType,
    Note,
    NoteLink,
    NoteSource,
    NoteType,
    NotFoundError,
    SignalRecord,
    ThreadState,
)


def _state(r: Any) -> ThreadState:
    return ThreadState(
        thread_id=r["thread_id"], topic_id=r["topic_id"], kind=r["kind"], stuck_streak=r["stuck_streak"],
        has_new_effort=bool(r["has_new_effort"]), needs_help=bool(r["needs_help"]), resumed_from=r["resumed_from"],
        corrected=bool(r["corrected"]),
    )


def _signals(r: Any) -> SignalRecord:
    return SignalRecord(
        turn_id=r["turn_id"], thread_id=r["thread_id"], intent=r["intent"], relation=r["relation"],
        topic_id=r["topic_id"], stuck=bool(r["stuck"]), effort=r["effort"], effort_quote=r["effort_quote"],
        tier_before=r["tier_before"], tier_after=r["tier_after"], rule=r["rule"], reason=r["reason"],
        approach=r["approach"], technique=r["technique"], skill=r["skill"], tools=tuple(json.loads(r["tools_json"])),
        corrects_turn_id=r["corrects_turn_id"], detail=json.loads(r["detail_json"]),
    )


def _note(r: Any) -> Note:
    return Note(
        id=r["id"], user_id=r["user_id"], topic_id=r["topic_id"], type=NoteType(r["type"]), text=r["text"],
        source=NoteSource(r["source"]), tier=r["tier"], session_id=r["session_id"], thread_id=r["thread_id"],
        turn_id=r["turn_id"], x=r["x"], y=r["y"], hidden=bool(r["hidden"]), edited=bool(r["edited"]),
        created_at=parse_dt(r["created_at"]), updated_at=parse_dt(r["updated_at"]),  # type: ignore[arg-type]
    )


class SqliteLearningRepository(_Repo):
    # ---- 每題的判斷狀態 ----

    def get_state(self, thread_id: str) -> ThreadState | None:
        r = self._one("SELECT * FROM thread_states WHERE thread_id = :t", t=thread_id)
        return _state(r) if r else None

    def save_state(self, state: ThreadState, now: datetime) -> None:
        self._exec(
            "INSERT INTO thread_states (thread_id, topic_id, kind, stuck_streak, has_new_effort, needs_help, "
            "resumed_from, corrected, updated_at) VALUES (:t, :topic, :kind, :streak, :effort, :help, :resumed, "
            ":corrected, :now) ON CONFLICT(thread_id) DO UPDATE SET topic_id = excluded.topic_id, "
            "kind = excluded.kind, stuck_streak = excluded.stuck_streak, has_new_effort = excluded.has_new_effort, "
            "needs_help = excluded.needs_help, resumed_from = excluded.resumed_from, "
            "corrected = excluded.corrected, updated_at = excluded.updated_at",
            t=state.thread_id, topic=state.topic_id, kind=state.kind, streak=state.stuck_streak,
            effort=int(state.has_new_effort), help=int(state.needs_help), resumed=state.resumed_from,
            corrected=int(state.corrected), now=iso(now),
        )

    def list_states(self) -> list[ThreadState]:
        return [_state(r) for r in self._all("SELECT * FROM thread_states")]

    # ---- 每輪的判讀 ----

    def add_signals(self, record: SignalRecord, now: datetime) -> None:
        self._exec(
            "INSERT INTO turn_signals (turn_id, thread_id, intent, relation, topic_id, stuck, effort, effort_quote, "
            "tier_before, tier_after, rule, reason, approach, technique, skill, tools_json, corrects_turn_id, "
            "detail_json, created_at) VALUES (:turn, :thread, :intent, :relation, :topic, :stuck, :effort, :quote, "
            ":before, :after, :rule, :reason, :approach, :technique, :skill, :tools, :corrects, :detail, :now)",
            turn=record.turn_id, thread=record.thread_id, intent=record.intent, relation=record.relation,
            topic=record.topic_id, stuck=int(record.stuck), effort=record.effort, quote=record.effort_quote,
            before=record.tier_before, after=record.tier_after, rule=record.rule, reason=record.reason,
            approach=record.approach, technique=record.technique, skill=record.skill, tools=_dumps(list(record.tools)),
            corrects=record.corrects_turn_id, detail=_dumps(record.detail), now=iso(now),
        )

    def get_signals(self, turn_id: str) -> SignalRecord | None:
        r = self._one("SELECT * FROM turn_signals WHERE turn_id = :t", t=turn_id)
        return _signals(r) if r else None

    def list_signals(self, thread_id: str) -> list[SignalRecord]:
        """不含被學生更正為「新問題」的那幾輪，它們不屬於這一題。"""
        return [_signals(r) for r in self._all(
            "SELECT s.* FROM turn_signals s JOIN turns t ON t.id = s.turn_id "
            "WHERE s.thread_id = :t AND s.turn_id NOT IN "
            "(SELECT corrects_turn_id FROM turn_signals WHERE corrects_turn_id IS NOT NULL) ORDER BY t.seq",
            t=thread_id)]

    # ---- 便利貼 ----

    def add_note(self, note: Note) -> None:
        self._exec(
            "INSERT INTO learning_notes (id, user_id, topic_id, type, text, source, tier, session_id, thread_id, "
            "turn_id, x, y, hidden, edited, created_at, updated_at) VALUES (:id, :user, :topic, :type, :text, "
            ":source, :tier, :session, :thread, :turn, :x, :y, :hidden, :edited, :created, :updated)",
            id=note.id, user=note.user_id, topic=note.topic_id, type=note.type.value, text=note.text,
            source=note.source.value, tier=note.tier, session=note.session_id, thread=note.thread_id,
            turn=note.turn_id, x=note.x, y=note.y, hidden=int(note.hidden), edited=int(note.edited),
            created=iso(note.created_at), updated=iso(note.updated_at),
        )

    def update_note(self, note: Note) -> None:
        self._exec(
            "UPDATE learning_notes SET topic_id = :topic, type = :type, text = :text, x = :x, y = :y, "
            "hidden = :hidden, edited = :edited, updated_at = :updated WHERE id = :id",
            id=note.id, topic=note.topic_id, type=note.type.value, text=note.text, x=note.x, y=note.y,
            hidden=int(note.hidden), edited=int(note.edited), updated=iso(note.updated_at),
        )

    def get_note(self, note_id: str) -> Note:
        r = self._one("SELECT * FROM learning_notes WHERE id = :id", id=note_id)
        if r is None:
            raise NotFoundError("便利貼", note_id)
        return _note(r)

    def list_notes(self, *, user_id: str, topic_id: str | None = None, thread_id: str | None = None,
                   turn_id: str | None = None, include_hidden: bool = False) -> list[Note]:
        where = ["user_id = :user"]
        params: dict[str, Any] = {"user": user_id}
        for col, value in (("topic_id", topic_id), ("thread_id", thread_id), ("turn_id", turn_id)):
            if value is not None:
                where.append(f"{col} = :{col}")
                params[col] = value
        if not include_hidden:
            where.append("hidden = 0")
        # 同一輪的便利貼時間相同，用 rowid 保持加入的順序
        sql = f"SELECT * FROM learning_notes WHERE {' AND '.join(where)} ORDER BY created_at, rowid"
        return [_note(r) for r in self._all(sql, **params)]

    def add_link(self, link: NoteLink) -> None:
        self._exec("INSERT OR IGNORE INTO note_links (from_id, to_id, type) VALUES (:a, :b, :t)",
                   a=link.from_id, b=link.to_id, t=link.type.value)

    def list_links(self) -> list[NoteLink]:
        return [NoteLink(from_id=r["from_id"], to_id=r["to_id"], type=LinkType(r["type"]))
                for r in self._all("SELECT * FROM note_links")]
