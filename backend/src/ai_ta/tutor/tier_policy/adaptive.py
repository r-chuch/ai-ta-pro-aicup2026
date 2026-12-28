"""自動分層規則表（docs/實作計畫.md 第 6.3 節）。

純函式：輸入這一輪的判讀結果、這一題的狀態與目前層級，輸出層級、規則編號、原因和引導方式。
規則由上往下比對，第一條符合的生效；每輪最多升一層，沒有任何一條會降層或跳層。
"""

from __future__ import annotations

from dataclasses import replace
from enum import StrEnum

from ai_ta.domain import HintTier, Intent, Relation, ThreadState, TurnSignals
from ai_ta.tutor.tier_policy.base import TierDecision

NEEDS_HELP_STREAK = 3  # 連續卡住幾次就標記「需要協助」


class Approach(StrEnum):
    OBSERVE = "確認觀察"
    COMPARE = "對照比較"
    CHOICE = "二選一"
    STEPS = "拆成小步"
    ADVANCE = "肯定並推進"
    NARROW = "縮小範圍"
    CONFIRM = "指出要確認的地方"
    RESUME = "接續上次"
    ANSWER = "直接回答"
    EXPLAIN = "說明規則"
    REFLECT = "請學生寫重點"


def decide(signals: TurnSignals, state: ThreadState, tier: HintTier) -> TierDecision:
    """tier：這一題目前的層級；回到舊問題時傳入舊問題的層級。"""
    s = signals

    def stay(rule: str, reason: str, approach: Approach) -> TierDecision:
        return TierDecision(tier, tier, reason, rule, approach.value)

    def up(rule: str, reason: str, approach: Approach) -> TierDecision:
        return TierDecision(tier.escalate(), tier, reason, rule, approach.value)

    if s.intent is Intent.VIOLATION:
        return stay("R1", "這個請求違反競賽規則，層級不變", Approach.EXPLAIN)
    if s.intent is Intent.FACT:
        return stay("R2", "查詢事實，直接回答，層級不變", Approach.ANSWER)
    if s.intent is Intent.RESOLVED:
        return stay("R3", "你表示已經解決，這一題結束", Approach.REFLECT)
    if s.relation is Relation.NEW:
        return TierDecision(HintTier.first(), HintTier.first(), "新的問題，從第 1 層開始", "R4a",
                            Approach.OBSERVE.value)
    if s.relation is Relation.RETURN:
        return stay("R4b", f"回到之前的問題，接續第 {int(tier)} 層", Approach.RESUME)
    if s.intent is Intent.ANSWER and not s.has_new_effort:
        return stay("R5", "只要求完整答案、沒有新的想法，層級不變", Approach.NARROW)

    if s.stuck:
        if tier is HintTier.DIRECTION:
            return up("R6", "第 1 層提示後還卡著，升到第 2 層", Approach.COMPARE)
        if tier is HintTier.SPECIFIC:
            if state.has_new_effort or s.has_new_effort:
                return up("R7", "你提出或試過自己的做法但仍卡住，升到第 3 層", Approach.ADVANCE)
            return stay("R8", "還卡著，但收到提示後還沒有新的想法，先用選擇題縮小範圍", Approach.CHOICE)
        return stay("R11", "第 3 層仍卡住，換個角度或拆成更小的問題", Approach.STEPS)
    if s.has_new_effort and (s.wants_how or s.intent is Intent.ANSWER) and not tier.is_last:
        return up("R9", f"你已經有具體做法，想知道怎麼實作，升到第 {int(tier) + 1} 層", Approach.ADVANCE)
    if s.has_new_effort:
        return stay("R10", "你有想法而且進展順利，層級不變", Approach.CONFIRM)
    return stay("R12", "同一題的追問，層級不變", Approach.OBSERVE if tier is HintTier.DIRECTION else Approach.STEPS)


def next_state(state: ThreadState, signals: TurnSignals, decision: TierDecision) -> ThreadState:
    """這一輪結束後的狀態。中途查事實不影響卡住次數與想法。"""
    if decision.rule in ("R1", "R2"):
        return state
    if decision.rule == "R3":
        return replace(state, stuck_streak=0, needs_help=False)
    streak = state.stuck_streak + 1 if signals.stuck else 0
    # 升級後重新計算：下一次升級需要「收到新提示之後」的想法
    effort = False if decision.changed else state.has_new_effort or signals.has_new_effort
    too_long = decision.rule == "R11" or streak >= NEEDS_HELP_STREAK
    needs_help = too_long or (state.needs_help and signals.stuck)
    return replace(state, stuck_streak=streak, has_new_effort=effort, needs_help=needs_help)
