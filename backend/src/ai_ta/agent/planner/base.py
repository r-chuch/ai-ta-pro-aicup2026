"""規劃器：選這一輪用哪個技能、要呼叫哪些工具。

誠信檢查、判讀、層級規則、輸出檢查和記錄是固定步驟，規劃器不能跳過，也不能決定層級。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from ai_ta.domain import Intent, TurnSignals

SKILL_OF_INTENT: dict[Intent, str] = {
    Intent.HELP: "guide-with-hints",
    Intent.ANSWER: "guide-with-hints",
    Intent.FACT: "answer-fact",
    Intent.RECALL: "recall-learning",
    Intent.REFLECT: "capture-reflection",
    Intent.RESOLVED: "capture-reflection",
}
INTENT_OF_SKILL: dict[str, Intent] = {
    "answer-fact": Intent.FACT,
    "recall-learning": Intent.RECALL,
    "capture-reflection": Intent.REFLECT,
}


@dataclass(frozen=True)
class Plan:
    skill: str  # 空字串：招呼、違規說明等不需要技能的情況
    tools: tuple[str, ...] = ()
    query: str = ""  # 有值時用這個查知識庫，否則用學生的話
    signals: TurnSignals | None = None  # 規劃器補充判斷意圖之後的判讀
    reason: str = ""


class Planner(Protocol):
    name: str

    async def plan(self, text: str, signals: TurnSignals) -> Plan: ...
