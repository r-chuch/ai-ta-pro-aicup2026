"""把引導摘要轉成指令與回覆：選回覆方式、組 prompt、把模型寫的話接上講義內容。

模型只寫「回應學生、說明這次的做法」這幾句；步驟、程式片段和引用的原文由程式取自講義。
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml

from ai_ta.agent.signals import rules
from ai_ta.ports.llm import ChatMessage
from ai_ta.ports.vector_store import ScoredChunk
from ai_ta.tutor.hint_brief import HintBrief
from ai_ta.tutor.output_check import SourceRef
from ai_ta.tutor.output_check.remediation import USED_FOR
from ai_ta.tutor.output_check.rule_based import copied_from_sources
from ai_ta.tutor.prompt_registry import PromptSet
from ai_ta.tutor.tier_policy import Approach

EXAMPLE_MARK = "【示範】\n"
REFERENCE_CHARS = 260
FACT_CHARS = 420
# 由程式直接組成、不呼叫模型的回覆方式
PROGRAM_STYLES = frozenset({"choice", "narrow", "resume", "offtopic"})
# 做法的說明、步驟、範例和提問由程式接在後面的回覆方式；模型只回應學生說的話。
# 3B 自己解釋做法時會說錯理由（docs/dev_log.md 第 39 則），所以理由和注意事項一律取自 topics.yaml。
LEAD_STYLES = frozenset({"technique", "example"})


@dataclass(frozen=True)
class Style:
    instruction: str
    leads: tuple[str, ...]  # 固定開頭；有好幾句時輪流使用


class StyleBook:
    def __init__(self, path: Path) -> None:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        self.styles = {k: Style(str(v["instruction"]).strip(), tuple(str(x).strip() for x in v["leads"]))
                       for k, v in raw.items()}

    def __getitem__(self, name: str) -> Style:
        return self.styles[name]


def choose_style(brief: HintBrief, *, has_code_hint: bool, found: bool) -> str:
    """found：沒有對應主題時，知識庫有沒有找到相關內容。"""
    if brief.approach == Approach.CHOICE.value and len(brief.choices) == 2:
        return "choice"
    if brief.approach == Approach.NARROW.value:
        return "narrow"
    if brief.approach == Approach.RESUME.value and not brief.student_idea and rules.substance(brief.student_text) < 12:
        return "resume"
    if not brief.topic_title:
        return "explain" if found else "offtopic"
    if brief.approach == Approach.CONFIRM.value:
        return "confirm"
    if brief.rule == "R12" and (brief.tier == 1 or brief.repeat or not brief.wants_how):
        return "explain"
    if brief.tier == 1:
        return "resume" if brief.last_stop and brief.look_at[:12] in "".join(brief.hints_given) else "direction"
    if brief.tier == 2:
        return "technique"
    return "example" if has_code_hint and not brief.repeat else "free_example"


# ---- 給模型的訊息 ----


def focus_of(brief: HintBrief, style: str) -> str:
    if style == "confirm" and brief.technique is not None:
        return brief.technique.watch
    return brief.look_at


# 講義裡寫給助教看的提問，不是要回答或引用的內容
_ASK_STUDENT = re.compile(r"(?:\*\*)?(?:可以)?反問學生(?:\*\*)?\s*[：:].*")


def _clean_reference(text: str) -> str:
    t = re.sub(r"```.*?```", "", text, flags=re.S)
    t = _ASK_STUDENT.sub("", t)
    return re.sub(r"\s+", " ", re.sub(r"[*#|>`]+", " ", t)).strip()


def brief_message(prompts: PromptSet, brief: HintBrief, style: str, reference: str, known: str = "") -> str:
    t = brief.technique if style == "free_example" else None
    following = brief.technique.name if brief.technique and style in LEAD_STYLES else ""
    asks = style in ("direction", "confirm")
    with_reference = style in ("explain", "free_example") or (style in LEAD_STYLES and asks_something(brief))
    return prompts.render(
        "brief.md.j2", topic=brief.topic_title,
        resume=brief.last_stop if brief.approach == Approach.RESUME.value else "",
        tried=list(brief.already_tried), hints=list(brief.hints_given),
        reference=reference if with_reference else "", known=known,
        student=brief.student_text, idea=brief.student_idea,
        focus="" if t or following or style == "explain" else focus_of(brief, style),
        name=t.name if t else "", why=t.why if t else "", following=following,
        ask=("你打算怎麼確認？" if style == "confirm" else brief.ask or "你目前觀察到什麼？") if asks else "",
    )


def build_messages(prompts: PromptSet, styles: StyleBook, *, skill: str, style: str, tier: int, user: str,
                   avoid: tuple[str, ...] = ()) -> list[ChatMessage]:
    spec = prompts.tier(tier)
    system = prompts.render("system.md.j2", skill=skill, tier=tier, tier_name=spec.name,
                            tier_instruction=spec.instruction, style_instruction=styles[style].instruction,
                            avoid=list(avoid))
    messages = [ChatMessage(role="system", content=system)]
    example = next(ex for ex in prompts.examples if ex.id == style)
    for t in example.turns:
        messages += [ChatMessage(role="user", content=EXAMPLE_MARK + t.question.strip()),
                     ChatMessage(role="assistant", content=t.reply)]
    return [*messages, ChatMessage(role="user", content=user)]


def reference_text(chunks: list[ScoredChunk], limit: int = REFERENCE_CHARS) -> str:
    return _clean_reference(chunks[0].chunk.text)[:limit] if chunks else ""


def fact_message(prompts: PromptSet, chunks: list[ScoredChunk], question: str) -> str:
    texts = [f"{c.chunk.doc_title}・{c.chunk.section_path.split(' > ')[-1]}："
             f"{_clean_reference(c.chunk.text)[:FACT_CHARS]}" for c in chunks]
    return prompts.render("fact.md.j2", chunks=texts, student=question)


# ---- 整理模型的草稿 ----

_LABEL = re.compile(r"【[^】\n]{1,14}】[：:]?")
_SPEAKER = re.compile(r"^\s*(?:助教|TA|AI TA)\s*[：:]\s*", re.I)
_BLOCK_START = re.compile(r"^\s*(?:```|#{1,4}\s|\d+[.、)]\s|[-*•]\s)", re.M)
_SENTENCE = re.compile(r"[^。！？!?\n]+[。！？!?]?")


def lead_sentences(brief: HintBrief, style: str) -> int:
    """模型寫的話最多留幾句。句子越多，3B 越容易自己編理由，所以只留必要的長度。"""
    if style in LEAD_STYLES:
        return 1 if brief.student_idea else 2
    return 2 if style == "direction" else 0  # 0：不限制


def clean_draft(draft: str, limit: int) -> str:
    """去掉模型抄進來的標題；有句數上限時只留開頭的敘述句。"""
    text = _SPEAKER.sub("", _LABEL.sub("", draft)).strip()
    if not limit:
        return text
    m = _BLOCK_START.search(text)
    if m and m.start() > 0:
        text = text[: m.start()]
    sentences = [s.strip() for s in _SENTENCE.findall(text.replace("**", "")) if s.strip()]
    kept = [s for s in sentences if not s.endswith(("？", "?"))]
    return "".join(kept[:limit]).strip()


_INFERENCE = re.compile(r"[，,；;]?\s*(?:所以|因此|因而|由此可知|可見)")
_CITES = re.compile(r"(?:\s*[、,]?\s*\[\d+\])+\s*[。.]?$")
_NO_ANSWER = re.compile(
    r"^\s*(?:文件|資料|參考資料|段落)[^。，]{0,8}(?:沒有|並未|未)[^。，]{0,4}(?:找到|提到|提供|說明)")


def drop_inference(answer: str, sources: Sequence[str]) -> str:
    """查事實時去掉模型自己的推論（「一個框不要跨多片模組，所以一張圖最多一個框」）；文件原本就有的保留。"""
    out = []
    for s in _SENTENCE.findall(answer):
        m = _INFERENCE.search(s)
        if m and copied_from_sources(_CITES.sub("", s[m.end():]), tuple(sources), 4)[2] < 0.8:
            head, cites = s[: m.start()].strip(), _CITES.search(s)
            if not head:
                continue
            s = head + ("" if _CITES.search(head) or not cites else cites.group(0).rstrip("。. ")) + "。"
        out.append(s)
    return "".join(out).strip()


def says_no_answer(answer: str) -> bool:
    """模型只說「資料沒有提到」，沒有其他內容。"""
    return bool(_NO_ANSWER.match(answer)) and len(_SENTENCE.findall(answer)) == 1


def asks_something(brief: HintBrief) -> bool:
    """學生雖然還卡著，但問了一個具體的問題（「偽彩色跟一般彩色差在哪？」），要先回答。"""
    return (not brief.student_idea and bool(re.search(r"[？?]|為什麼|什麼|差在哪|怎麼", brief.student_text))
            and rules.substance(brief.student_text) >= 6)


def needs_model(brief: HintBrief, style: str) -> bool:
    """學生只說「還是不懂」時沒有內容可以回應，開頭用固定句，不讓模型猜他的意思。"""
    return style not in LEAD_STYLES or bool(brief.student_idea) or asks_something(brief)


def fixed_lead(styles: StyleBook, brief: HintBrief, style: str, times: int = 0) -> str:
    """不經過模型的開頭；學生有想法時一定會引用他的原話。"""
    t = brief.technique
    focus = focus_of(brief, style) or "先找一個具體的例子，確認實際發生什麼事"
    leads = styles[style].leads
    lead = leads[times % len(leads)].format(
        name=t.name if t else "把問題拆小", why=(t.why if t else "").rstrip("。"),
        focus=focus.rstrip("。"), idea=brief.student_idea)
    if not brief.student_idea:
        return lead
    idea = brief.student_idea if len(brief.student_idea) <= 60 else brief.student_idea[:58] + "……"
    return f"你提到「{idea}」。{lead}"


# ---- 組成回覆 ----


def _question(text: str) -> str:
    return f"**{text.strip().strip('*').strip()}**"


EXPLAIN_ASK = "這樣有回答到你的問題嗎？接下來你打算先做哪一步？"
_LAST_QUESTION = re.compile(r"(?:^|(?<=[。！!\n]))[^。！!\n]*[？?]\**\s*$")


def drop_last_questions(text: str) -> str:
    """去掉結尾的提問，改用主題表裡的問題（模型抄問題時偶爾會抄錯字或重複）。整段都是問題時保留原文。"""
    out = text.rstrip()
    while m := _LAST_QUESTION.search(out):
        out = out[: m.start()].rstrip().removesuffix("**").rstrip()
    return out or text


def technique_note(brief: HintBrief, style: str) -> str:
    """做法的名稱、理由與注意事項，內容取自主題表。"""
    t = brief.technique
    if t is None:
        return ""
    watch = f"要注意：{t.watch.rstrip('。')}。" if style == "technique" else ""
    return f"**{'可以試試' if style == 'technique' else '接下來示範'}：{t.name}**\n\n{t.why.rstrip('。')}。{watch}"


def compose(prompts: PromptSet, brief: HintBrief, style: str, lead: str, code_hint: SourceRef | None) -> str:
    closing = prompts.tier(brief.tier).closing
    if style == "technique":
        flow = f"可以照這個順序做：\n\n{code_hint.flow}" if code_hint and code_hint.flow else ""
        return "\n\n".join(p for p in (lead, technique_note(brief, style), flow, _question(closing)) if p)
    if style == "example":
        assert code_hint is not None
        example = USED_FOR.sub("", code_hint.text).strip()
        return "\n\n".join((lead, technique_note(brief, style), example, _question(closing)))
    if style in ("direction", "explain"):
        ask = EXPLAIN_ASK if style == "explain" else brief.ask or closing
        return f"{drop_last_questions(lead)}\n\n{_question(ask)}"
    if re.search(r"[？?]", lead):
        return lead
    return f"{lead}\n\n{_question(closing if style == 'free_example' else '你打算怎麼確認？')}"


def program_reply(brief: HintBrief, style: str, *, code_hint: SourceRef | None, times: int = 0) -> str:
    """不需要模型的回覆。times：這一題之前用過幾次同樣的回覆方式，用來換下一個步驟。"""
    if style == "choice":
        a, b = brief.choices
        return ("沒關係，先不用全部弄懂，我們二選一就好：\n\n"
                f"**A. {a.pick}**：{a.why}。\n\n**B. {b.pick}**：{b.why}。\n\n"
                "**你會先試哪一個？說一個理由就好。**")
    if style == "narrow":
        steps = re.findall(r"^\s*\d+[.、]\s*(.+)$", code_hint.flow, re.M) if code_hint else []
        if times and not steps and brief.ask:  # 沒有步驟可以換，就改問這一題的問題，不要一字不變地重複
            return f"程式我還是不能直接給，不過可以陪你做第一步。先回答這個問題就好：\n\n**{brief.ask}**"
        step = steps[times % len(steps)].strip() if steps else (
            brief.technique.name if brief.technique else brief.look_at or "先找出一個可以單獨檢查的步驟")
        said = f"你提到「{brief.student_idea}」，可以從這裡往下做。" if brief.student_idea else ""
        return ("完整的程式要由你自己完成，這樣之後才改得動，審查時也說得清楚。"
                f"{said}我們把它縮小成一步就好：\n\n**{step.rstrip('。')}**。\n\n"
                "**這一步你會怎麼做？卡在哪裡就直接告訴我。**")
    if style == "resume":
        return (f"我們接著上次的進度：{brief.last_stop or '這一題還沒解決'}。\n\n"
                "**從那之後有沒有新的結果？現在卡在哪一步？**")
    return ("這個問題在比賽文件和講義裡沒有找到相關內容，我不想用猜的回答你。\n\n"
            "**你想解決的是比賽的哪一個步驟？例如資料、模型、門檻或提交檔。**")


def hint_note(brief: HintBrief, style: str, code_hint: SourceRef | None) -> str:
    """貼到學習地圖的一句話。確認、追問和縮小範圍不算新的提示。"""
    if style == "choice":
        return "二選一：" + "／".join(c.pick for c in brief.choices)
    if style == "direction":
        return brief.look_at
    if style in ("technique", "free_example") and brief.technique:
        return brief.technique.name
    if style == "example" and code_hint:
        return f"範例：{code_hint.name}"
    return ""


# ---- 查證回答 ----

_UNIT = re.compile(r"[^。！？!?\n]{6,}[。！？!?]?")


def quote_candidates(chunk: ScoredChunk) -> list[str]:
    """段落裡可以引用的句子（表格列、條列也拆開），去掉排版符號。"""
    out = []
    for m in _UNIT.finditer(_ASK_STUDENT.sub("", re.sub(r"```.*?```", "", chunk.chunk.text, flags=re.S))):
        s = re.sub(r"\s+", " ", re.sub(r"[*#>`]+", "", m.group(0)).replace("|", " ")).strip(" -・")
        if 8 <= len(s) <= 140 and not re.search(r"^[-: ]+$", s):
            out.append(s)
    return out


def quote_block(quote: str, source: str, n: int) -> str:
    return f"> 原文：「{quote}」\n> ——{source} [{n}]" if quote else ""


def cited_numbers(text: str) -> list[int]:
    return [int(n) for n in re.findall(r"\[(\d+)\]", text)]
