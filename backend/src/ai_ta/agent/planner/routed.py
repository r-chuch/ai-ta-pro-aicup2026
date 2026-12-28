"""小模型用的規劃器（預設）：先看用語規則判斷的意圖，沒有明確說法時再比對各技能的範例句。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from typing import Any

from ai_ta.agent.planner.base import INTENT_OF_SKILL, SKILL_OF_INTENT, Plan
from ai_ta.agent.skills import SkillBook
from ai_ta.agent.tools.submission import looks_like_submission
from ai_ta.domain import Effort, Intent, TurnSignals

Embed = Callable[[Sequence[str]], Awaitable[Any]]


class RoutedPlanner:
    name = "routed"

    def __init__(self, skills: SkillBook, embed: Embed | None = None, *, min_similarity: float = 0.80,
                 margin: float = 0.05) -> None:
        self.skills = skills
        self.embed = embed
        self.min_similarity = min_similarity
        self.margin = margin

    async def plan(self, text: str, signals: TurnSignals) -> Plan:
        if "check-submission" in self.skills and looks_like_submission(text):
            return self._plan("check-submission", signals, "訊息裡有提交檔的 JSON")
        if signals.intent in (Intent.CHAT, Intent.VIOLATION):
            return Plan("", signals=signals, reason="不需要技能")
        if signals.intent is Intent.HELP and signals.effort is Effort.NONE and not signals.stuck:
            hit = await self._similar(text)
            if hit:
                skill, why = hit
                intent = INTENT_OF_SKILL.get(skill)
                if intent is not None:
                    signals = replace(signals, intent=intent, reasons=(*signals.reasons, f"技能：{why}"))
                    return self._plan(skill, signals, why)
        return self._plan(SKILL_OF_INTENT[signals.intent], signals, f"意圖是{signals.intent.value}")

    def _plan(self, skill: str, signals: TurnSignals, reason: str) -> Plan:
        return Plan(skill, self.skills[skill].tools, signals=signals, reason=reason)

    async def _similar(self, text: str) -> tuple[str, str] | None:
        """和某個技能的範例句很像，而且明顯比「分層引導」更像，才改選那個技能。"""
        if self.embed is None:
            return None
        pairs = [(s.name, e) for s in self.skills.routed for e in s.route_examples]
        vecs = await self.embed([text, *(e for _, e in pairs)])
        if vecs is None:
            return None
        sims = vecs[1:] @ vecs[0]
        best: dict[str, tuple[float, str]] = {}
        for (name, example), s in zip(pairs, sims, strict=True):
            best[name] = max(best.get(name, (0.0, "")), (float(s), example))
        name, (score, example) = max(best.items(), key=lambda kv: kv[1][0])
        guide = best.get("guide-with-hints", (0.0, ""))[0]
        if name == "guide-with-hints" or score < self.min_similarity or score - guide < self.margin:
            return None
        return name, f"和「{example}」相似（{score:.2f}）"
