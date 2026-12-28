"""OutputChecker 介面：check(reply, tier, context) -> CheckResult(passed, violations[], metrics)。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol


class ViolationCode(StrEnum):
    CODE_TOO_LONG = "CODE_TOO_LONG"
    FULL_DEFINITION = "FULL_DEFINITION"
    TIER_CODE_LIMIT = "TIER_CODE_LIMIT"
    THINK_LEAK = "THINK_LEAK"
    TOO_LONG = "TOO_LONG"
    BAD_CITATION = "BAD_CITATION"
    NO_PROMPTING = "NO_PROMPTING"
    EMPTY_REPLY = "EMPTY_REPLY"
    REPETITION = "REPETITION"
    UNGROUNDED_NUMBER = "UNGROUNDED_NUMBER"
    SAME_AS_BEFORE = "SAME_AS_BEFORE"
    TOO_SHORT = "TOO_SHORT"
    SIMPLIFIED_CHARS = "SIMPLIFIED_CHARS"
    COPIED_CONTEXT = "COPIED_CONTEXT"
    INTERNAL_LABEL = "INTERNAL_LABEL"
    ECHO_QUESTION = "ECHO_QUESTION"
    META_VOICE = "META_VOICE"
    EXAMPLE_LEAK = "EXAMPLE_LEAK"
    # 期末專題新增（agent/steps.py）
    IDEA_IGNORED = "IDEA_IGNORED"  # 學生說了想法，回覆卻完全沒有回應
    TECHNIQUE_LEAK = "TECHNIQUE_LEAK"  # 第 1 層就說出具體技巧
    COMPLETE_SOLUTION = "COMPLETE_SOLUTION"  # 程式碼是這一題的完整解答
    EARLY_VERDICT = "EARLY_VERDICT"  # 第 1 層還沒確認就說學生的想法對
    MISSTATED = "MISSTATED"  # 學生只是打算做，回覆卻說他試過了
    UNKNOWN_FUNCTION = "UNKNOWN_FUNCTION"  # 範例呼叫了講義和常用套件都沒有的函式


@dataclass(frozen=True)
class Violation:
    code: ViolationCode
    message: str
    blocking: bool
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code.value, "message": self.message, "blocking": self.blocking, "detail": self.detail}


@dataclass(frozen=True)
class CheckContext:
    n_sources: int = 0
    # 本輪模型「看得到」的文字：檢索片段、學生的問題與想法、之前的對話。
    # None 表示不做數字依據檢查（例如事後重新驗證時已拿不到片段全文）。
    grounding_text: str | None = None
    # 本問題串之前 TA 說過的話；按「更多提示」卻得到幾乎一樣的回覆時要擋下。
    previous_replies: tuple[str, ...] = ()
    # 本輪檢索片段的原文；回覆大段照抄片段時要擋下（小模型會把 FAQ 整段貼出來，答非所問）
    source_texts: tuple[str, ...] = ()
    # 本輪學生的問題與想法；回覆只是把問題重抄一次時要擋下
    student_text: str = ""
    # 和本輪問題無關的示範對話裡的問句；回覆照抄這些問句時要擋下
    example_questions: tuple[str, ...] = ()


@dataclass(frozen=True)
class CheckRules:
    max_code_lines: int = 10
    per_tier_code_lines: dict[int, int] = field(default_factory=lambda: {1: 0, 2: 3, 3: 10})
    block_definitions: bool = True
    max_reply_chars: int = 600
    # 以下是換成 qwen2.5:0.5b 之後加的小模型防線（docs/dev_log.md）
    block_repetition: bool = True
    block_ungrounded_numbers: bool = True
    # 兩位數以上的整數與「十個」「二十張」這類中文數量也要有出處（「706 張影像」「最多十個頂點」）；個位數太常見，不檢查
    ungrounded_integers: bool = True
    block_same_as_before: bool = True
    same_as_before_ratio: float = 0.8
    min_reply_chars: int = 12  # 只算中英數字；0 = 不檢查
    fix_simplified: bool = True
    # 照抄檢索片段：只算連續 ≥ copy_min_run 字（中英數字）相同的片段。
    # 照抄的字數 ≥ copy_min_total 且佔回覆 ≥ copy_max_ratio，或單一片段 ≥ copy_max_run 字，就擋下。
    # 引用一句規則原文（約 40 字）配上自己的提示不會被擋。
    block_copied_context: bool = True
    copy_min_run: int = 12
    copy_min_total: int = 30
    copy_max_ratio: float = 0.5
    copy_max_run: int = 80
    block_echo: bool = True  # 扣掉和學生問題相同的片段後，自己的內容少於 min_reply_chars 就擋下
    block_meta_voice: bool = True  # 用第三人稱談「學生」（「讓學生自己思考」）就擋下：要直接對學生說「你」
    block_example_leak: bool = True  # 照抄不相關示範的問句（「你打算從哪裡讀每張影像的寬高？」）就擋下

    def tier_limit(self, tier: int) -> int:
        return min(self.per_tier_code_lines.get(int(tier), self.max_code_lines), self.max_code_lines)


@dataclass(frozen=True)
class CheckResult:
    passed: bool
    text: str  # 清理後的文字（已移除 <think> 與無效引用）
    violations: tuple[Violation, ...] = ()
    metrics: dict[str, Any] = field(default_factory=dict)

    @property
    def blocking(self) -> list[Violation]:
        return [v for v in self.violations if v.blocking]

    @property
    def codes(self) -> list[str]:
        return [v.code.value for v in self.violations]

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "violations": [v.to_dict() for v in self.violations],
            "metrics": self.metrics,
        }


class OutputChecker(Protocol):
    name: str
    rules: CheckRules

    def check(self, reply: str, tier: int, context: CheckContext) -> CheckResult: ...
