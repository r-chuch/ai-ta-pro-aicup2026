"""每一輪對學生的判讀結果（docs/實作計畫.md 第 6.2 節）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Intent(StrEnum):
    HELP = "help"  # 求助、解題（不確定時的預設）
    FACT = "fact"  # 查規則、定義、時程
    ANSWER = "answer"  # 只要完整答案或程式
    RESOLVED = "resolved"  # 表示已經解決
    RECALL = "recall"  # 回顧自己的學習歷程
    REFLECT = "reflect"  # 要記錄反思
    CHAT = "chat"  # 打招呼、道謝
    VIOLATION = "violation"  # 要求違反競賽規則


class Relation(StrEnum):
    NEW = "new"  # 新的問題
    SAME = "same"  # 同一題（不確定時的預設）
    RETURN = "return"  # 回到以前沒解決的問題


class Effort(StrEnum):
    NONE = "none"
    IDEA = "idea"  # 猜測、計畫、選擇
    ATTEMPT = "attempt"  # 做過的事與結果


INTENT_LABELS: dict[Intent, str] = {
    Intent.HELP: "求助",
    Intent.FACT: "查詢事實",
    Intent.ANSWER: "要完整答案",
    Intent.RESOLVED: "已解決",
    Intent.RECALL: "回顧歷程",
    Intent.REFLECT: "記錄反思",
    Intent.CHAT: "閒聊",
    Intent.VIOLATION: "違反競賽規則",
}


@dataclass(frozen=True)
class TurnSignals:
    intent: Intent = Intent.HELP
    relation: Relation = Relation.SAME
    topic_id: str | None = None
    topic_score: float = 0.0
    return_to: str | None = None  # relation = return 時要接續的問題串
    stuck: bool = False
    effort: Effort = Effort.NONE
    effort_quote: str = ""  # 學生的原話，一定是訊息裡的一段
    effort_new: bool = False  # 和之前說過的、上一則提示都不一樣
    bad_result: bool = False  # 試過但結果不好
    wants_how: bool = False  # 想知道怎麼實作
    technique: str = ""  # 學生打算做、或正在問的做法（techniques 的 id）；看不出來時是空的
    how_question: str = ""  # 問「這個做法要怎麼進行」的那個分句；只問「接下來怎麼辦」時是空的
    fact_question: str = ""  # 求助的同時也問了事實（「總分怎麼算？我應該先做哪個？」）的那一句
    reasons: tuple[str, ...] = field(default=())  # 每個判斷的依據，給追蹤面板看

    @property
    def has_new_effort(self) -> bool:
        return self.effort is not Effort.NONE and self.effort_new


@dataclass(frozen=True)
class ThreadState:
    """每一題另外記住的狀態。"""

    thread_id: str
    topic_id: str | None = None
    kind: str = "guide"  # guide | fact | utility（回顧、閒聊等，不列入歷史）
    stuck_streak: int = 0
    has_new_effort: bool = False  # 收到最近一次升級的提示後，有沒有提出新的想法或嘗試
    needs_help: bool = False
    resumed_from: str | None = None  # 接續哪一個舊問題串
    corrected: bool = False  # 換題判斷被學生更正過


@dataclass(frozen=True)
class SignalRecord:
    """寫進 turn_signals 的一筆紀錄（只能新增）。"""

    turn_id: str
    thread_id: str
    intent: str
    relation: str
    topic_id: str | None
    stuck: bool
    effort: str
    effort_quote: str
    tier_before: int
    tier_after: int
    rule: str
    reason: str
    approach: str
    technique: str
    skill: str
    tools: tuple[str, ...]
    corrects_turn_id: str | None = None
    detail: dict[str, object] = field(default_factory=dict)
