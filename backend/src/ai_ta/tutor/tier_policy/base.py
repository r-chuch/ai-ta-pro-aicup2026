"""TierPolicy 介面：決定這一輪用哪個層級。舊版 ButtonTierPolicy 由按鈕決定；新版規則表見 adaptive.py。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from ai_ta.domain import HintTier, QuestionThread, Turn, TurnKind


@dataclass(frozen=True)
class TierDecision:
    tier: HintTier
    previous: HintTier
    reason: str
    rule: str = ""  # 套用的規則編號（adaptive.py）；按鈕版沒有編號
    approach: str = ""  # 這一輪的引導方式

    @property
    def changed(self) -> bool:
        return self.tier != self.previous


class TierPolicy(Protocol):
    name: str

    def decide(
        self, thread: QuestionThread, kind: TurnKind, history: Sequence[Turn], user_text: str
    ) -> TierDecision: ...
