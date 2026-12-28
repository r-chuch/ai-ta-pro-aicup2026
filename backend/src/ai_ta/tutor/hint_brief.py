"""本輪引導摘要（docs/實作計畫.md 第 6.4 節）：每一輪重新整理要給模型的指令。

每層的內容與程式碼上限固定；學生說了什麼、試過什麼、給過什麼提示、這次給哪個技巧，每輪都不同。
技巧、理由和注意事項來自 topics.yaml，模型只負責把它接上學生的話。
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from ai_ta.domain import Effort, Intent, Technique, Topic, TurnSignals
from ai_ta.tutor.tier_policy.adaptive import Approach
from ai_ta.tutor.tier_policy.base import TierDecision

MAX_LISTED = 3


@dataclass(frozen=True)
class PastEffort:
    """學生在這個主題說過的想法或做過的嘗試（原話）。"""

    kind: Effort
    quote: str


@dataclass(frozen=True)
class HintMemory:
    """這一題（以及學習地圖上同一主題）之前的紀錄，時間由舊到新。"""

    efforts: tuple[PastEffort, ...] = ()
    given: tuple[tuple[int, str], ...] = ()  # (層級, 技巧 id)：這一題已經給過的技巧
    hints: tuple[str, ...] = ()  # 給過的提示（便利貼上的一句話）
    last_stop: str = ""  # 回到舊問題或同主題的舊紀錄時，提醒上次停在哪裡


@dataclass(frozen=True)
class HintBrief:
    tier: int
    rule: str
    approach: str
    topic_title: str
    student_text: str
    student_idea: str = ""
    already_tried: tuple[str, ...] = ()
    hints_given: tuple[str, ...] = ()
    look_at: str = ""
    ask: str = ""
    technique: Technique | None = None
    choices: tuple[Technique, ...] = ()
    bad_result: bool = False
    repeat: bool = False  # 這個技巧在同一層已經給過，要換個角度說
    wants_answer: bool = False
    wants_how: bool = False  # 追問某個做法要怎麼寫
    last_stop: str = ""
    material: tuple[str, ...] = ()  # 沒有對應主題時，改用檢索到的段落
    avoid: tuple[str, ...] = field(default=())

    def to_dict(self) -> dict[str, Any]:
        """寫進追蹤面板與稽核紀錄的內容。"""
        return {
            "tier": self.tier, "rule": self.rule, "approach": self.approach, "topic": self.topic_title,
            "student_idea": self.student_idea, "already_tried": list(self.already_tried),
            "hints_given": list(self.hints_given), "technique": self.technique.name if self.technique else "",
            "choices": [c.pick for c in self.choices], "avoid": list(self.avoid), "last_stop": self.last_stop,
        }


def attempted(topic: Topic, memory: HintMemory, signals: TurnSignals) -> list[Technique]:
    """學生實際試過的技巧（只是想到、還沒做的不算）。"""
    quotes = [e.quote for e in memory.efforts if e.kind is Effort.ATTEMPT]
    if signals.effort is Effort.ATTEMPT:
        quotes.append(signals.effort_quote)
    return [t for t in topic.techniques if any(t.mentioned_in(q) for q in quotes)]


def planned(topic: Topic, memory: HintMemory, signals: TurnSignals) -> list[Technique]:
    """學生說想用的技巧，最近說的在前面。"""
    quotes = [e.quote for e in memory.efforts if e.kind is Effort.IDEA]
    if signals.effort is Effort.IDEA:
        quotes.append(signals.effort_quote)
    out: list[Technique] = []
    for q in reversed(quotes):
        out += [t for t in topic.techniques if t.mentioned_in(q) and t not in out]
    return out


def choose_technique(topic: Topic, tier: int, signals: TurnSignals, memory: HintMemory, text: str = "") -> Technique:
    """第 2、3 層要給的技巧：優先接著學生自己的做法；試過而且效果不好就換一個沒試過的。"""
    if signals.wants_how and not signals.effort_quote:  # 「過採樣要怎麼寫？」：直接講他問的那一個
        asked = next((t for t in topic.techniques if t.mentioned_in(text)), None)
        if asked is not None:
            return asked
    tried = attempted(topic, memory, signals)
    given = [topic.technique(tid) for _, tid in memory.given]
    given_here = {tid for lv, tid in memory.given if lv == tier}
    now = [t for t in topic.techniques if t.mentioned_in(signals.effort_quote or "")]

    if now and not signals.bad_result and not (signals.effort is Effort.ATTEMPT and tier == 2):
        return now[0]  # 他正在做或想做這個：幫他往下走
    fresh = [t for t in topic.techniques if t not in tried]
    order: list[Technique] = [t for t in planned(topic, memory, signals) if t in fresh]
    if tier >= 3:
        order += [t for t in reversed(given) if t is not None and t in fresh]  # 上一層剛講過的
    order += [t for t in fresh if t not in given] + fresh
    if not order:  # 每個做法都試過了
        order = list(topic.techniques)
    unseen = next((t for t in order if t.id not in given_here), None)
    # 沒試過的都給過了：把剛給的那個再拆細，不要退回他已經試過、效果不好的做法
    return unseen or next((t for t in reversed(given) if t in order), order[0])


def choose_pair(topic: Topic, signals: TurnSignals, memory: HintMemory) -> tuple[Technique, ...]:
    """二選一：剛給過的那個放前面，再配一個沒試過的。"""
    tried = attempted(topic, memory, signals)
    fresh = [t for t in topic.techniques if t not in tried] or list(topic.techniques)
    last = [t for t in fresh if memory.given and t.id == memory.given[-1][1]]
    order = list(dict.fromkeys([*last, *fresh, *topic.techniques]))
    return tuple(order[:2])


def technique_to_confirm(topic: Topic, signals: TurnSignals, memory: HintMemory, text: str = "") -> Technique:
    """學生正在進行某個做法時，提醒的是那個做法要注意的事：這次提到的優先，其次是剛給的。"""
    now = next((t for t in topic.techniques if t.mentioned_in(signals.effort_quote or "")), None)
    last = topic.technique(memory.given[-1][1]) if memory.given else None
    return now or last or choose_technique(topic, 2, signals, memory, text)


def build_brief(
    *, signals: TurnSignals, decision: TierDecision, topic: Topic | None, text: str, memory: HintMemory,
    material: Sequence[str] = (),
) -> HintBrief:
    tier = int(decision.tier)
    base: dict[str, Any] = {
        "tier": tier, "rule": decision.rule, "approach": decision.approach, "student_text": text,
        "student_idea": signals.effort_quote, "bad_result": signals.bad_result,
        "wants_answer": signals.intent is Intent.ANSWER, "last_stop": memory.last_stop,
        "wants_how": signals.wants_how, "hints_given": memory.hints[-MAX_LISTED:],
    }
    if topic is None:
        return HintBrief(topic_title="", material=tuple(material), **base)
    tried = attempted(topic, memory, signals)
    technique: Technique | None = None
    choices: tuple[Technique, ...] = ()
    if decision.approach == Approach.CHOICE.value:
        choices = choose_pair(topic, signals, memory)
    elif tier >= 2 and decision.approach == Approach.CONFIRM.value:
        technique = technique_to_confirm(topic, signals, memory, text)
    elif tier >= 2 and decision.approach == Approach.NARROW.value and memory.given and signals.effort_quote == "":
        technique = topic.technique(memory.given[-1][1])  # 只縮小範圍，不換到別的做法
    elif tier >= 2:
        technique = choose_technique(topic, tier, signals, memory, text)
    avoid = [f"再建議「{t.name}」" for t in tried if t != technique]
    avoid += [f"重複「{h}」" for h in memory.hints[-1:]]
    return HintBrief(
        topic_title=topic.title, look_at=topic.look_at, ask=topic.ask, technique=technique, choices=choices,
        already_tried=tuple(t.name for t in tried)[-MAX_LISTED:], avoid=tuple(avoid),
        repeat=technique is not None and (tier, technique.id) in memory.given, **base,
    )


_STOCK = re.compile(
    r"我|你|的|了|還是|還|不太|不|懂|會|知道|怎麼|可以|再|說|一點|提示|嗎|呢|啊|喔|吧|請|那|這個|這|就|是|有|很|都|"
    r"要|想|試過|試了|然後|所以|因為|結果|可是|但是|應該|覺得|猜|把|用|先|在|和|跟")
_ASCII = re.compile(r"[A-Za-z_]{2,}|\d+(?:\.\d+)?")


def mentions_idea(reply: str, quote: str) -> bool:
    """回覆有沒有提到學生說的內容：任何一個英文詞、數字，或去掉常用字之後的兩字詞相同就算。"""
    words = {w.lower() for w in _ASCII.findall(quote)}
    low = reply.lower()
    if any(w in low for w in words):
        return True
    parts = [re.sub(r"[^一-鿿]", "", p) for p in _STOCK.split(quote)]
    grams = {p[i:i + 2] for p in parts for i in range(len(p) - 1)}
    if not grams and not words:
        return True  # 沒有可以比對的內容
    return any(g in reply for g in grams)
