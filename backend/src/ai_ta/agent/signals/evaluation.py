"""判讀學生的準確度：用 benchmark/signals_gold.yaml 計算換題、想法、卡住、意圖與「不該升級卻升級」。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ai_ta.agent.signals.analyzer import StudentAnalyzer, ThreadView
from ai_ta.domain import Effort, HintTier, Intent, Relation, ThreadState, TurnSignals
from ai_ta.tutor.tier_policy.adaptive import decide


@dataclass(frozen=True)
class SignalCase:
    split: str
    context: str
    text: str
    intent: Intent
    relation: Relation
    stuck: bool
    effort: Effort
    current: ThreadView | None
    others: tuple[ThreadView, ...]


@dataclass
class SignalReport:
    n: int = 0
    correct: dict[str, int] = field(default_factory=dict)
    wrong: list[dict[str, Any]] = field(default_factory=list)
    should_not_escalate: int = 0
    escalated_wrongly: int = 0
    should_escalate: int = 0
    missed_escalation: int = 0

    def rate(self, key: str) -> float:
        return self.correct.get(key, 0) / max(1, self.n)

    def summary(self) -> dict[str, Any]:
        return {
            "n": self.n,
            **{k: round(self.rate(k), 3) for k in ("intent", "relation", "stuck", "effort")},
            "wrong_escalation": f"{self.escalated_wrongly}/{self.should_not_escalate}",
            "missed_escalation": f"{self.missed_escalation}/{self.should_escalate}",
        }


def _view(d: dict[str, Any], thread_id: str) -> ThreadView:
    return ThreadView(thread_id=thread_id, title=d["title"], topic_id=d.get("topic"), tier=int(d.get("tier", 1)),
                      efforts=tuple(d.get("efforts") or ()), last_reply=d.get("last_reply", ""))


def load_cases(path: Path, split: str | None = None) -> list[SignalCase]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    out = []
    for name in ("tune", "test"):
        if split and name != split:
            continue
        for ctx, intent, relation, stuck, effort, text in raw[name]:
            c = raw["contexts"][ctx]
            out.append(SignalCase(
                split=name, context=ctx, text=text, intent=Intent(intent), relation=Relation(relation),
                stuck=bool(stuck), effort=Effort(effort),
                current=_view(c["current"], f"{ctx}-current") if c.get("current") else None,
                others=tuple(_view(o, f"{ctx}-other{i}") for i, o in enumerate(c.get("others") or ()))))
    return out


def _tier_change(case: SignalCase, s: TurnSignals) -> int:
    tier = HintTier(case.current.tier if case.current else 1)
    return int(decide(s, ThreadState(case.context), tier).tier) - int(tier)


async def evaluate(analyzer: StudentAnalyzer, cases: list[SignalCase]) -> SignalReport:
    rep = SignalReport(n=len(cases))
    for case in cases:
        got = await analyzer.analyze(case.text, current=case.current, others=case.others)
        gold = TurnSignals(intent=case.intent, relation=case.relation, stuck=case.stuck, effort=case.effort,
                           effort_new=case.effort is not Effort.NONE, wants_how=got.wants_how)
        checks = {
            "intent": got.intent is gold.intent,
            "relation": got.relation is gold.relation,
            "stuck": got.stuck == gold.stuck,
            # 想法和嘗試對升級規則的效果相同，只看有沒有
            "effort": (got.effort is Effort.NONE) == (gold.effort is Effort.NONE),
        }
        for k, ok in checks.items():
            rep.correct[k] = rep.correct.get(k, 0) + ok
        want, have = _tier_change(case, gold), _tier_change(case, got)
        if want > 0:
            rep.should_escalate += 1
            rep.missed_escalation += have <= 0
        else:
            rep.should_not_escalate += 1
            rep.escalated_wrongly += have > 0
        if not all(checks.values()) or (want > 0) != (have > 0):
            rep.wrong.append({
                "context": case.context, "text": case.text, "missed": [k for k, ok in checks.items() if not ok],
                "got": f"{got.intent} {got.relation} stuck={got.stuck} {got.effort}「{got.effort_quote}」",
                "gold": f"{gold.intent} {gold.relation} stuck={gold.stuck} {gold.effort}",
                "tier": f"應 {want:+d}，實際 {have:+d}", "reasons": got.reasons,
            })
    return rep
