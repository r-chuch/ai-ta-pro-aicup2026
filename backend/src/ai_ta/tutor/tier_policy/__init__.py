from ai_ta.tutor.tier_policy.adaptive import Approach, decide, next_state
from ai_ta.tutor.tier_policy.base import TierDecision, TierPolicy
from ai_ta.tutor.tier_policy.button import ButtonTierPolicy


def get_tier_policy(name: str) -> TierPolicy:
    """舊版流程（/dev 頁、基準測試）用的策略。新版流程直接呼叫 adaptive.decide()，不經過按鈕。"""
    if name == "button":
        return ButtonTierPolicy()
    raise ValueError(f"未知的 tier_policy：{name}")


__all__ = [
    "Approach",
    "ButtonTierPolicy",
    "TierDecision",
    "TierPolicy",
    "decide",
    "get_tier_policy",
    "next_state",
]
