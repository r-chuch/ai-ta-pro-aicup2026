"""處理被擋下的回覆。

1. retry_messages：把違規原因填進 retry_as_hint 模板，要求模型依目前層級改寫成提示。
2. fallback：重試仍不通過時的保底，依 mode：
   - grounded（預設）：有檢索到相關片段時，指向排名第一的片段，附上該片段寫好的「可以反問學生」問句
     （tiers.yaml 的 grounded）。內容來自文件，不是模型寫的，所以不會答非所問或說錯。沒有相關片段就用固定提示。
   - strip_code：移除程式碼區塊、保留草稿的文字。實測 0.5B 的草稿刪掉程式碼後常常只剩空話
     （「好的！讓我們開始吧。……」），所以不再是預設（docs/dev_log.md 第 32 則）。
   - template：一律用該層級的固定提示。
   不截斷太長的草稿：長草稿通常是離題的長篇，截短後送出反而像是正常回答（第 31 則）。
   保底結果一定會再跑一次檢查，確保最後送到學生面前的回覆違規率為 0。
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from ai_ta.ports.llm import ChatMessage
from ai_ta.tutor.output_check.base import CheckContext, CheckResult, OutputChecker, ViolationCode
from ai_ta.tutor.output_check.code_extract import extract_code, find_full_definition
from ai_ta.tutor.prompt_registry import PromptSet

PLACEHOLDER = "（程式碼已移除：先試著自己寫出{what}這一步）"
MIN_USEFUL_CHARS = 30
_MEANINGFUL = re.compile(r"[0-9A-Za-z一-鿿]")
_COPY_HINTS = re.compile(r"^.*(直接複製|複製就可以|直接執行就可以|完整的實作|完整程式如下|完整的程式).*$", re.M)
# 自寫講義每一節寫好的反問句：「**可以反問學生**：……？」
_ASK_LINE = re.compile(
    r"(?:\*\*)?\s*(?:可以)?反問學生\s*(?:\*\*)?\s*[：:]\s*(?:\*\*)?\s*([^\n]+?)\s*(?:\*\*)?\s*$", re.M)

_FLOW = re.compile(r"^\*\*流程架構\*\*[ \t]*\n(.+?)(?=\n\s*\n\*\*|\Z)", re.M | re.S)
USED_FOR = re.compile(r"^用在：.*\n+", re.M)
_FENCED = re.compile(r"^```[^\n]*\n.*?^```[ \t]*$", re.M | re.S)


_LEAD_END = re.compile(r"^\s*(```|\*\*(可以用|流程|關鍵|自己要補)|#|\d+[.、)]\s|[-*•]\s)", re.M)
_SENTENCE = re.compile(r"[^。！？!?\n]+[。！？!?]?")
LEAD_MAX_CHARS = 80


def code_hint_lead(draft: str) -> str:
    """從模型草稿取出開頭那一句：第一個程式區塊、條列或小標之前，用「你」開頭、把話講完的句子。沒有就回傳空字串。

    只收一句：實測 1.5B 的第一句通常是在回應學生的想法，後面幾句常常開始講錯技術細節，
    或沿用前兩層的「需要範例可以按更多提示」（docs/dev_log.md 第 37 則）。
    """
    m = _LEAD_END.search(draft)
    head = draft[: m.start()] if m else draft
    for found in _SENTENCE.finditer(head.replace("**", "")):
        s = found.group().strip()
        if s.startswith("你") and s.endswith(("。", "！", "!")) and len(s) <= LEAD_MAX_CHARS and "更多提示" not in s:
            return s
    return ""


@dataclass(frozen=True)
class SourceRef:
    """保底提示要指向的檢索片段（本輪 prompt 裡的第 n 段）。"""

    n: int
    doc_title: str
    section_path: str
    text: str

    @property
    def name(self) -> str:
        """最後一層章節名稱。"""
        return self.section_path.split(" > ")[-1].strip()

    @property
    def flow(self) -> str:
        """程式提示講義的「流程架構」那幾步。"""
        m = _FLOW.search(self.text)
        return m.group(1).strip() if m else ""

    @property
    def label(self) -> str:
        """「[1]《評分指標與優化方向》的「總分由哪些部分組成」」。只取最後一層章節，太長的截短。"""
        section = self.name
        if not section or section == self.doc_title:
            return f"[{self.n}]《{self.doc_title}》"
        if len(section) > 40:
            section = section[:38] + "…"
        return f"[{self.n}]《{self.doc_title}》的「{section}」"

    def ask_question(self) -> str | None:
        """片段裡寫好的反問句；沒有、或不是問句就回傳 None。"""
        m = _ASK_LINE.search(self.text)
        if not m:
            return None
        q = m.group(1).strip().strip("*").strip()
        return q if q.endswith(("？", "?")) else None


@dataclass(frozen=True)
class FallbackResult:
    text: str
    mode: str  # code_hint | grounded | strip_code | template
    check: CheckResult


class Remediator:
    def __init__(self, prompts: PromptSet, checker: OutputChecker, *, mode: str = "grounded",
                 retry_mode: str = "rewrite") -> None:
        self.p = prompts
        self.checker = checker
        self.mode = mode
        # rewrite：把被擋下的草稿放回對話，要求「改寫成提示」（適合 4B 以上的模型）。
        # regenerate：不放草稿，只在原本的學生訊息後面註明原因、重新回答。小模型看到自己的草稿會照抄一遍。
        self.retry_mode = retry_mode if prompts.has_template("retry_fresh.md.j2") else "rewrite"

    def retry_messages(
        self, base: Sequence[ChatMessage], draft: str, result: CheckResult, tier: int
    ) -> list[ChatMessage]:
        spec = self.p.tier(tier)
        kw = {
            "violations": [v for v in result.violations if v.blocking],
            "tier": tier,
            "tier_name": spec.name,
            "tier_instruction": spec.instruction,
            "code_limit": self.checker.rules.tier_limit(tier),
            "max_chars": min(250, self.checker.rules.max_reply_chars),
        }
        if self.retry_mode == "regenerate" and base and base[-1].role == "user":
            note = self.p.render("retry_fresh.md.j2", **kw)
            last = base[-1]
            return [*base[:-1], ChatMessage(role="user", content=f"{last.content}\n\n{note}")]
        instruction = self.p.render("retry_as_hint.md.j2", **kw)
        return [*base, ChatMessage(role="assistant", content=draft), ChatMessage(role="user", content=instruction)]

    def code_hint_text(self, tier: int, ref: SourceRef, lead: str = "") -> str:
        """模型寫的開頭＋講義內容。Tier 2 只接流程架構；Tier 3 接整節（去掉只給檢索用的「用在：」）。

        函式和程式不讓模型重寫：1.5B 照著講義改寫時常常改壞，或寫到超過 10 行（docs/dev_log.md 第 37 則）。
        """
        spec = self.p.tier(tier)
        body = USED_FOR.sub("", ref.text).strip()
        question = spec.closing.strip().strip("*").strip()
        return (spec.code_hint.replace("{ref}", ref.label).replace("{lead}", lead or spec.code_hint_lead)
                .replace("{name}", ref.name).replace("{flow}", ref.flow).replace("{body}", body)
                .replace("{question}", question).strip())

    def check_code_hint(self, draft: str, tier: int, ctx: CheckContext, ref: SourceRef) -> CheckResult:
        """先檢查模型寫的開頭（沒有合格的句子就用固定的開頭），再接上講義內容，檢查整則回覆。"""
        ctx = self._with_note(ctx, ref)
        lead = code_hint_lead(draft)
        if lead:
            res = self.checker.check(lead, tier, ctx)
            # 開頭本來就只有一句，後面會接上講義內容，不算太短
            if any(v.blocking and v.code is not ViolationCode.TOO_SHORT for v in res.violations):
                return res
            lead = res.text
        return self.checker.check(self.code_hint_text(tier, ref, lead), tier,
                                  replace(ctx, previous_replies=(), source_texts=()))

    @staticmethod
    def _with_note(ctx: CheckContext, ref: SourceRef) -> CheckContext:
        """講義裡的數字算有根據。Tier 2 的講義不在參考資料裡，要另外加進來。"""
        if ctx.grounding_text is None:
            return ctx
        return replace(ctx, grounding_text=f"{ctx.grounding_text}\n{ref.section_path}\n{ref.text}")

    def fallback(self, draft: str, tier: int, ctx: CheckContext,
                 sources: Sequence[SourceRef] = (), *, code_hint: SourceRef | None = None) -> FallbackResult:
        """sources：本輪檢索到、而且信心夠的片段（依排名）；沒有相關片段時傳空的。

        code_hint：Tier 2、3 的程式提示。"""
        if code_hint is not None:
            res = self.checker.check(self.code_hint_text(tier, code_hint), tier,
                                     replace(self._with_note(ctx, code_hint), previous_replies=(), source_texts=()))
            if res.passed:
                return FallbackResult(res.text, "code_hint", res)
        if self.mode == "grounded" and sources:
            grounded = self.grounded_text(tier, sources[0])
            if grounded:
                # 反問句是刻意引用片段原文，不套用照抄檢查；連續兩輪都保底時內容可能一樣，不套用 SAME_AS_BEFORE
                res = self.checker.check(grounded, tier, replace(ctx, previous_replies=(), source_texts=()))
                if res.passed:
                    return FallbackResult(res.text, "grounded", res)
        if self.mode == "strip_code":
            stripped = self._strip_code(draft)
            res = self.checker.check(stripped, tier, ctx)
            if res.passed and len(_MEANINGFUL.findall(res.text)) >= MIN_USEFUL_CHARS:
                return FallbackResult(res.text, "strip_code", res)
        template = self.p.tier(tier).fallback
        # 固定提示是最後一道防線：連續兩輪都走到保底時內容會一樣，不套用 SAME_AS_BEFORE
        res = self.checker.check(template, tier, replace(ctx, previous_replies=()))
        if not res.passed:  # pragma: no cover - 由單元測試保證模板本身合規
            raise RuntimeError(f"Tier {tier} 的保底提示沒有通過輸出檢查：{res.codes}")
        return FallbackResult(res.text, "template", res)

    def grounded_text(self, tier: int, ref: SourceRef) -> str | None:
        spec = self.p.tier(tier)
        if not spec.grounded:
            return None
        question = (ref.ask_question() if int(tier) < 3 else None) or spec.closing.strip().strip("*").strip()
        if not question:
            return None
        snippet = self.source_snippet(tier, ref) if spec.grounded_code else None
        if snippet:
            return (spec.grounded_code.replace("{ref}", ref.label).replace("{code}", snippet)
                    .replace("{question}", question))
        text = spec.grounded.replace("{ref}", ref.label).replace("{question}", question)
        # 不允許程式碼的層級（Tier 1）連行內程式碼也不行：反問句裡的 `allow_nan=False` 改成一般文字
        return text.replace("`", "") if self.checker.rules.tier_limit(tier) == 0 else text

    def source_snippet(self, tier: int, ref: SourceRef) -> str | None:
        """片段裡第一段圍欄程式碼（含圍欄）；沒有、超過該層級上限、或有完整定義就回傳 None。"""
        for m in _FENCED.finditer(ref.text):
            blocks = extract_code(m.group(0))
            if (0 < blocks.code_lines <= self.checker.rules.tier_limit(tier)
                    and not any(find_full_definition(b.text, b.lang) for b in blocks.blocks)):
                return m.group(0).strip()
        return None

    @staticmethod
    def _strip_code(draft: str) -> str:
        ex = extract_code(draft)
        if not ex.blocks:
            return _COPY_HINTS.sub("", draft).strip()
        lines = draft.splitlines()
        out: list[str] = []
        spans: dict[int, tuple[int, str]] = {}
        for b in ex.blocks:
            if b.start_line is None:
                continue
            n = len(b.text.splitlines()) + (2 if b.kind == "fenced" else 0)
            name = find_full_definition(b.text, b.lang)
            what = f" `{name}` " if name else ""
            spans[b.start_line] = (n, PLACEHOLDER.format(what=what))
        i = 0
        while i < len(lines):
            if i in spans:
                n, placeholder = spans[i]
                out.append(placeholder)
                i += max(1, n)
                continue
            out.append(lines[i])
            i += 1
        text = "\n".join(out)
        text = _COPY_HINTS.sub("", text)
        return re.sub(r"\n{3,}", "\n\n", text).strip()
