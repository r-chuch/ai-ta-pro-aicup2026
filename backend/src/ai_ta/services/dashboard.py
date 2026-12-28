"""學習歷程儀表板：各 Phase 的問題數、輪數、平均到達層級、解決率、反思完成度、基準題數（S2-1、S2-3、S2-4）。"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from ai_ta.domain import PHASE_LABELS, Phase, ThreadStatus, TurnKind
from ai_ta.ports.audit import AuditEventType, AuditFilter, AuditLog
from ai_ta.ports.repositories import BenchRepository, SessionRepository, ThreadRepository, TurnRepository
from ai_ta.services.reflection import ReflectionService

BENCH_TITLE_PREFIX = "基準測試："


class DashboardService:
    def __init__(
        self,
        *,
        sessions: SessionRepository,
        threads: ThreadRepository,
        turns: TurnRepository,
        reflections: ReflectionService,
        bench: BenchRepository,
        audit: AuditLog,
    ) -> None:
        self.sessions = sessions
        self.threads = threads
        self.turns = turns
        self.reflections = reflections
        self.bench = bench
        self.audit = audit

    def summary(self) -> dict[str, Any]:
        bench_sessions = {s.id for s in self.sessions.list(include_archived=True)
                          if s.title.startswith(BENCH_TITLE_PREFIX)}
        threads = [t for t in self.threads.list_all() if t.session_id not in bench_sessions]
        turns_by_thread = defaultdict(list)
        for t in self.turns.list_all():
            if t.session_id not in bench_sessions:
                turns_by_thread[t.thread_id].append(t)
        feedback: dict[str, list[int]] = defaultdict(list)
        thread_phase = {t.id: t.phase for t in threads}
        for ev in self.audit.iter_events(AuditFilter(types=[AuditEventType.FEEDBACK.value])):
            ph = thread_phase.get(ev.thread_id or "")
            if ph:
                feedback[ph.value].append(int(ev.payload.get("rating", 0)))
        refl = {r.phase.value: r for r in self.reflections.status() if r}
        bench_q = self.bench.list_questions()

        phases: list[dict[str, Any]] = []
        for ph in Phase:
            ths = [t for t in threads if t.phase is ph]
            trs = [x for t in ths for x in turns_by_thread[t.id]]
            closed = [t for t in ths if t.status is not ThreadStatus.OPEN]
            resolved = [t for t in ths if t.status is ThreadStatus.RESOLVED]
            max_tiers = [max(int(x.tier) for x in turns_by_thread[t.id]) for t in ths if turns_by_thread[t.id]]
            r = refl.get(ph.value)
            fb = feedback.get(ph.value, [])
            phases.append({
                "phase": ph.value,
                "label": PHASE_LABELS[ph],
                "threads": len(ths),
                "turns": len(trs),
                "asks": sum(1 for x in trs if x.kind is TurnKind.ASK and not x.gated),
                "more_hints": sum(1 for x in trs if x.kind is TurnKind.MORE_HINTS),
                "followups": sum(1 for x in trs if x.kind is TurnKind.FOLLOWUP),
                "gated": sum(1 for x in trs if x.gated),
                "with_thinking": sum(1 for x in trs if x.user_thinking.strip()),
                "avg_max_tier": round(sum(max_tiers) / len(max_tiers), 2) if max_tiers else None,
                "resolved": len(resolved),
                "resolve_rate": round(len(resolved) / len(closed), 2) if closed else None,
                "rewritten": sum(1 for x in trs if x.rewritten),
                "feedback_up": sum(1 for v in fb if v > 0),
                "feedback_down": sum(1 for v in fb if v < 0),
                "reflection": r.model_dump(mode="json") if r else None,
                "bench_questions": sum(1 for q in bench_q if q.phase is ph),
                "used": len(trs) > 0,
            })
        head = self.audit.head()
        return {
            "phases": phases,
            "totals": {
                "threads": len(threads),
                "turns": sum(p["turns"] for p in phases),
                "phases_used": sum(1 for p in phases if p["used"]),
                "reflections_done": sum(1 for p in phases if p["reflection"] and p["reflection"]["in_range"]),
                "bench_questions": len(bench_q),
                "audit_events": self.audit.count(),
                "audit_head": head.hash if head else None,
            },
        }
