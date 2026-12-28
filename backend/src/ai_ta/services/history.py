"""HistoryService：搜尋與篩選歷史對話，以及重新載入一段對話。"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from ai_ta.domain import Phase, SignalRecord, ThreadStatus, TopicCatalog, Turn
from ai_ta.ports.repositories import LearningRepository, SessionRepository, ThreadRepository, TurnRepository


class HistoryService:
    def __init__(self, *, sessions: SessionRepository, threads: ThreadRepository, turns: TurnRepository,
                 learning: LearningRepository, catalog: TopicCatalog) -> None:
        self.sessions = sessions
        self.threads = threads
        self.turns = turns
        self.learning = learning
        self.catalog = catalog

    def _status(self, status: ThreadStatus, needs_help: bool, resumed: bool) -> str:
        if resumed:
            return "resumed"  # 已經在別的對話接續
        if status is ThreadStatus.RESOLVED:
            return "resolved"
        return "needs_help" if needs_help else "open"

    def search(self, *, query: str = "", phase: Phase | None = None, topic_id: str | None = None,
               status: str | None = None) -> list[dict[str, Any]]:
        """每一題一列，最近的在前面。招呼、回顧這類對話不列入。"""
        states = {s.thread_id: s for s in self.learning.list_states()}
        resumed = {s.resumed_from for s in states.values() if s.resumed_from}
        titles = {s.id: s.title for s in self.sessions.list(include_archived=True)}
        words = [w.lower() for w in query.split() if w]
        out = []
        for t in self.threads.list_all():
            state = states.get(t.id)
            if state is None or state.kind == "utility":
                continue  # 沒有 state 的是舊版流程（/dev 頁）建立的問題
            turns = self.turns.list_by_thread(t.id)
            if not turns:
                continue
            topic = self.catalog.find(state.topic_id)
            st = self._status(t.status, state.needs_help, t.id in resumed)
            text = "\n".join([t.title, *(f"{x.user_text}\n{x.assistant_text}" for x in turns)])
            if ((phase and t.phase is not phase) or (topic_id and state.topic_id != topic_id)
                    or (status and st != status) or not all(w in text.lower() for w in words)):
                continue
            out.append({
                "thread_id": t.id, "session_id": t.session_id, "session_title": titles.get(t.session_id, ""),
                "title": t.title, "kind": state.kind, "phase": t.phase.value, "phase_label": t.phase.label,
                "topic_id": state.topic_id, "topic_title": topic.title if topic else None, "status": st,
                "tier": int(t.current_tier), "turn_count": len(turns), "last_at": turns[-1].created_at,
                "snippet": _snippet(text, words) if words else _clip(turns[-1].assistant_text),
            })
        return sorted(out, key=lambda r: r["last_at"], reverse=True)

    def conversation(self, session_id: str) -> dict[str, Any]:
        """一段對話的全部訊息（依時間），附上每輪的層級、判讀與便利貼。"""
        s = self.sessions.get(session_id)
        turns = [x for t in self.threads.list_by_session(session_id) for x in self.turns.list_by_thread(t.id)]
        turns.sort(key=lambda x: x.created_at)
        records = {x.id: self.learning.get_signals(x.id) for x in turns}
        corrected = {r.corrects_turn_id for r in records.values() if r and r.corrects_turn_id}
        notes: dict[str, list[Any]] = {}
        for n in self.learning.list_notes(user_id=s.user_id):
            if n.turn_id:
                notes.setdefault(n.turn_id, []).append(asdict(n))
        # 目前的主題：中途查的事實（R2）不算，除非整段對話只查過事實
        said = [r for x in reversed(turns) if (r := records[x.id]) and r.rule and r.topic_id]
        current = next((r.topic_id for r in said if r.rule != "R2"), said[0].topic_id if said else None)
        return {"id": s.id, "title": s.title, "created_at": s.created_at, "topic_id": current,
                "turns": [self.turn_json(x, records[x.id], corrected=x.id in corrected, notes=notes.get(x.id, []))
                          for x in turns]}

    def turn_json(self, x: Turn, r: SignalRecord | None, *, corrected: bool = False,
                  notes: list[Any] | None = None) -> dict[str, Any]:
        topic = self.catalog.find(r.topic_id) if r else None
        return {
            "id": x.id, "thread_id": x.thread_id, "user_text": x.user_text, "assistant_text": x.assistant_text,
            "tier": int(x.tier), "created_at": x.created_at, "latency_ms": x.latency_ms, "model": x.model,
            "rewritten": x.rewritten, "fallback": x.fallback_used, "corrected": corrected,
            "sources": [asdict(ref) for ref in x.retrieved], "notes": notes or [],
            "signals": None if r is None else {
                "intent": r.intent, "relation": r.relation, "rule": r.rule, "reason": r.reason, "skill": r.skill,
                "approach": r.approach, "tier_before": r.tier_before, "tier_after": r.tier_after,
                "topic_id": r.topic_id, "topic_title": topic.title if topic else None, "tools": list(r.tools),
                "why": r.detail.get("why", []), "style": r.detail.get("style", "")},
        }


def _clip(text: str, n: int = 80) -> str:
    t = " ".join(text.replace("*", "").replace("`", "").split())
    return t if len(t) <= n else t[:n] + "…"


def _snippet(text: str, words: list[str], around: int = 36) -> str:
    flat = " ".join(text.split())
    i = min((p for w in words if (p := flat.lower().find(w)) >= 0), default=0)
    start = max(0, i - around)
    return ("…" if start else "") + _clip(flat[start:], around * 2 + 10)
