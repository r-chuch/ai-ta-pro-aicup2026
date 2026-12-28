"""PromptBuilder：組出送給 LLM 的 messages。

結構：system（規則、層級指示）→ 示範對話（≥ 3 段，user／assistant 成對）→ 本問題串歷史 → 本輪學生訊息。
檢索片段（<context>）預設放在 system；context_placement: user 改放在本輪學生訊息開頭（和示範對話的格式相同）。
示範依相關程度排序，最相關的放在最後、最靠近本輪提問。
超出 token 預算時依序裁減：先縮短歷史，再減少片段數，示範對話維持至少 3 段。
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from ai_ta.domain import Phase, Turn, TurnKind
from ai_ta.ports.llm import ChatMessage
from ai_ta.ports.vector_store import ScoredChunk
from ai_ta.tutor.prompt_registry import Example, PromptSet
from ai_ta.tutor.token_budget import TokenBudget, estimate_tokens, truncate_to_tokens

EXAMPLE_PREFIX = "【示範 {id}】"
EXAMPLES_NOTE = "\n\n接下來先有幾段標著【示範】的示範對話（不是這位學生的紀錄），之後才是這位學生真正的提問。"
MORE_HINTS_TEXT = "（按下「更多提示」）"


@dataclass
class PromptInput:
    phase: Phase
    tier: int
    kind: TurnKind
    question: str  # 本輪學生輸入；more_hints 時為空
    thinking: str
    thread_question: str  # 問題串的原始問題（more_hints 時放進本輪訊息）
    history: Sequence[Turn] = ()
    chunks: Sequence[ScoredChunk] = ()
    low_confidence: bool = False
    code_hint: bool = False  # Tier 2、3 找到程式提示：改用寫開頭的短 prompt


@dataclass
class BuiltPrompt:
    messages: list[ChatMessage]
    prompt_version: str
    example_ids: list[str]
    chunks: list[ScoredChunk]
    history_turns_used: int
    token_estimate: int
    block_tokens: dict[str, int] = field(default_factory=dict)
    trims: list[str] = field(default_factory=list)


def score_example(ex: Example, *, phase: Phase, tier: int, text: str, has_thinking: bool) -> int:
    lowered = text.lower()
    hit = any(t and t.lower() in lowered for t in ex.triggers)
    score = 0
    # 有觸發詞的示範是針對特定主題寫的：只有 Phase 相同、主題不同時不加分。
    # 否則「crack 很少」的示範會被選進每一題 data 問題，模型就跟著問 crack 的數量（docs/dev_log.md 第 33 則）。
    if ex.phase == phase.value and (hit or not ex.triggers):
        score += 2
    elif ex.phase == "any":
        score += 1
    if tier in ex.tiers:
        score += 1
    if hit:
        score += 3
    if ex.when_no_thinking and not has_thinking:
        score += 3
    return score


class PromptBuilder:
    def __init__(
        self,
        prompts: PromptSet,
        *,
        budget: TokenBudget,
        examples_in_prompt: int = 3,
        max_reply_chars: int = 600,
        history_turns: int | None = None,
        history_mode: str = "messages",
        context_placement: str = "system",
    ) -> None:
        self.p = prompts
        self.budget = budget
        self.n_examples = max(3, examples_in_prompt)
        self.max_reply_chars = max_reply_chars
        self.history_turns = history_turns
        # messages：之前的回合照原樣放成 user／assistant 訊息（適合 4B 以上的模型）。
        # digest：之前的回覆只在本輪學生訊息裡列一行摘要。小模型（qwen2.5:0.5b）看到完整的 assistant 訊息
        #         會整段照抄，按「更多提示」也得到一樣的回覆（docs/dev_log.md）。
        self.history_mode = history_mode
        # user：檢索片段放在本輪學生訊息開頭。示範對話的參考資料在 user 訊息裡；片段只放 system 時，
        #       離提問最近的「[1]」是最後一段示範的。qwen2.5:1.5b 實測沒有比較好（docs/dev_log.md 第 33 則）。
        self.context_placement = context_placement

    # ---- 各區塊 ----

    def system_message(self, inp: PromptInput, chunks: Sequence[ScoredChunk]) -> str:
        spec = self.p.tier(inp.tier)
        text = self.p.render(
            "system.md.j2",
            phase=inp.phase.value,
            phase_label=inp.phase.label,
            tier=inp.tier,
            tier_name=spec.name,
            tier_instruction=spec.instruction,
            low_confidence=inp.low_confidence,
            chunks=[sc.chunk for sc in chunks],
            context_in_system=self.context_placement != "user",
            max_chars=min(250, self.max_reply_chars),
        )
        return text + EXAMPLES_NOTE

    @staticmethod
    def context_block(chunks: Sequence[ScoredChunk]) -> str:
        """片段的文字格式和 system.md.j2 的 <context> 區塊相同：「[n] 〔文件〕〔章節〕」加內文。"""
        if not chunks:
            return "（本輪沒有檢索到文件）"
        return "\n\n".join(
            f"[{i}] 〔{sc.chunk.doc_title}〕〔{sc.chunk.section_path}〕\n{sc.chunk.text}"
            for i, sc in enumerate(chunks, start=1)
        )

    def user_message(self, *, kind: str, tier: int, question: str, thinking: str, context: str = "",
                     previous: Sequence[dict[str, object]] = ()) -> str:
        body = self.p.render(
            "user_turn.md.j2",
            kind=kind,
            tier=tier,
            tier_name=self.p.tier(tier).name,
            question=question,
            thinking=thinking,
            previous=list(previous),
        )
        return f"<context>\n{context}\n</context>\n\n{body}" if context else body

    def example_messages(self, ex: Example) -> list[ChatMessage]:
        msgs: list[ChatMessage] = []
        for i, t in enumerate(ex.turns):
            user = self.user_message(kind=t.kind, tier=t.tier, question=t.question, thinking=t.thinking,
                                     context=t.context)
            if i == 0:
                user = EXAMPLE_PREFIX.format(id=ex.id) + "\n" + user
            msgs.append(ChatMessage(role="user", content=user))
            msgs.append(ChatMessage(role="assistant", content=t.reply))
        return msgs

    def history_messages(self, history: Sequence[Turn]) -> list[ChatMessage]:
        msgs: list[ChatMessage] = []
        for t in history:
            q = "" if t.kind is TurnKind.MORE_HINTS else t.user_text
            msgs.append(ChatMessage(role="user", content=self.user_message(
                kind=t.kind.value, tier=int(t.tier), question=q, thinking=t.user_thinking)))
            msgs.append(ChatMessage(role="assistant", content=t.assistant_text))
        return msgs

    @staticmethod
    def history_digest(history: Sequence[Turn]) -> list[dict[str, object]]:
        """digest 模式：每一輪只留層級、學生的問題與 TA 回覆的開頭（去掉程式碼與排版）。

        「請先寫想法」的回合不放；誠信閘門的回合要放，模型才知道前面已經說明過規則（追問「只改兩個框而已」時）。
        """
        out: list[dict[str, object]] = []
        for t in history:
            if t.gate == "thinking" or not t.assistant_text:
                continue
            question = "（更多提示）" if t.kind is TurnKind.MORE_HINTS else _clip(t.user_text, _DIGEST_QUESTION)
            out.append({"tier": int(t.tier), "question": question, "hint": _clip(t.assistant_text, _DIGEST_HINT)})
        return out

    def select_examples(self, inp: PromptInput, *, prefer_short: bool = False) -> list[Example]:
        text = f"{inp.question}\n{inp.thinking}\n{inp.thread_question}"
        has_thinking = bool(inp.thinking.strip())
        scored = sorted(
            self.p.examples,
            key=lambda ex: (
                -score_example(ex, phase=inp.phase, tier=inp.tier, text=text, has_thinking=has_thinking),
                self._example_tokens(ex) if prefer_short else 0,
                ex.id,
            ),
        )
        if prefer_short:
            # 只在分數最高的一半候選裡挑短的，避免挑到完全無關的示範
            pool = scored[: max(self.n_examples, len(scored) // 2 + 1)]
            pool.sort(key=self._example_tokens)
            picked = pool[: self.n_examples]
        else:
            picked = scored[: self.n_examples]
        # 最相關的放在最後：小模型最容易沿用緊接在提問前面的那一段示範
        rank = {ex.id: i for i, ex in enumerate(scored)}
        return sorted(picked, key=lambda ex: -rank[ex.id])

    def _example_tokens(self, ex: Example) -> int:
        return sum(estimate_tokens(m.content) + 4 for m in self.example_messages(ex))

    def _code_hint_prompt(self, inp: PromptInput, chunks: list[ScoredChunk], trims: list[str]) -> BuiltPrompt:
        """有程式提示時的短 prompt：模型只把學生的想法改寫成一句開頭。

        用完整的 system prompt 時，1.5B 分不清這一輪只要寫開頭，會沿用前兩層的問句（docs/dev_log.md 第 37 則）。
        chunks 不放進訊息，但要留在紀錄裡：第 1 段就是接在開頭後面的講義內容。
        """
        spec = self.p.tier(inp.tier)
        thinking = truncate_to_tokens(inp.thinking.strip() or inp.question or inp.thread_question, self.budget.user)
        system = ChatMessage(role="system", content=spec.code_hint_system)
        examples = [m for ex_thinking, reply in spec.code_hint_examples
                    for m in (ChatMessage(role="user", content=ex_thinking),
                              ChatMessage(role="assistant", content=reply))]
        user = ChatMessage(role="user", content=thinking)
        blocks = {
            "system": estimate_tokens(system.content) + 4,
            "examples": sum(estimate_tokens(m.content) + 4 for m in examples),
            "history": 0,
            "user": estimate_tokens(user.content) + 4,
        }
        return BuiltPrompt(
            messages=[system, *examples, user],
            prompt_version=self.p.version,
            example_ids=[f"T3-{i}" for i in range(1, len(spec.code_hint_examples) + 1)],
            chunks=chunks,
            history_turns_used=0,
            token_estimate=sum(blocks.values()),
            block_tokens=blocks,
            trims=trims,
        )

    # ---- 組裝 ----

    def build(self, inp: PromptInput) -> BuiltPrompt:
        b = self.budget
        trims: list[str] = []

        # 片段：依排名放入，直到超過 context 預算（至少放 1 段）
        chunks: list[ScoredChunk] = []
        used = 0
        for sc in inp.chunks:
            cost = estimate_tokens(sc.chunk.embed_text()) + 8
            if chunks and used + cost > b.context:
                trims.append(f"context 預算 {b.context}：捨棄排名 {sc.rank} 之後的片段")
                break
            chunks.append(sc)
            used += cost

        if inp.code_hint and self.p.tier(inp.tier).code_hint_system:
            return self._code_hint_prompt(inp, chunks, trims)

        examples = self.select_examples(inp)
        history = list(inp.history)
        if self.history_turns is not None and len(history) > self.history_turns:
            history = history[-self.history_turns :]

        cur_question = inp.question
        if inp.kind is TurnKind.MORE_HINTS:
            cur_question = inp.thread_question
        digest = self.history_mode == "digest"

        def student_text(hist: Sequence[Turn]) -> str:
            text = self.user_message(kind=inp.kind.value, tier=inp.tier, question=cur_question,
                                     thinking=inp.thinking, previous=self.history_digest(hist) if digest else ())
            return truncate_to_tokens(text, b.user * 3) if estimate_tokens(text) > b.user * 3 else text

        def current_user(hist: Sequence[Turn]) -> str:
            text = student_text(hist)  # 只截學生的輸入，片段另由 context 預算控制
            if self.context_placement == "user":
                text = f"<context>\n{self.context_block(chunks)}\n</context>\n\n{text}"
            return text

        if estimate_tokens(student_text(())) > b.user * 3:
            trims.append("學生輸入過長，已截斷")

        def assemble() -> tuple[list[ChatMessage], dict[str, int]]:
            sys_msg = ChatMessage(role="system", content=self.system_message(inp, chunks))
            ex_msgs = [m for ex in examples for m in self.example_messages(ex)]
            hist_msgs = [] if digest else self.history_messages(history)
            user_text = current_user(history)
            msgs = [sys_msg, *ex_msgs, *hist_msgs, ChatMessage(role="user", content=user_text)]
            blocks = {
                "system": estimate_tokens(sys_msg.content) + 4,
                "examples": sum(estimate_tokens(m.content) + 4 for m in ex_msgs),
                "history": sum(estimate_tokens(m.content) + 4 for m in hist_msgs),
                "user": estimate_tokens(user_text) + 4,
            }
            return msgs, blocks

        msgs, blocks = assemble()
        limit = b.prompt_limit

        # 1. 先縮短歷史：較舊的回覆截短（只做一次），再從最舊的開始丟
        shortened = False
        while sum(blocks.values()) > limit and history:
            if not shortened and blocks["history"] > b.history and any(
                len(t.assistant_text) > _SHORT_REPLY for t in history[:-1]
            ):
                history = [
                    _shorten(t) if i < len(history) - 1 else t for i, t in enumerate(history)
                ]
                shortened = True
                trims.append("歷史：較舊的回覆已截短")
            else:
                history = history[1:]
                trims.append("歷史：捨棄最舊的一輪")
            msgs, blocks = assemble()

        # 2. 再減少片段數（至少保留 1 段）
        while sum(blocks.values()) > limit and len(chunks) > 1:
            dropped = chunks.pop()
            trims.append(f"片段：捨棄排名 {dropped.rank}")
            msgs, blocks = assemble()

        # 3. 示範改挑較短的，但維持至少 3 段
        if sum(blocks.values()) > limit:
            examples = self.select_examples(inp, prefer_short=True)
            trims.append("示範：改用較短的示範對話")
            msgs, blocks = assemble()

        return BuiltPrompt(
            messages=msgs,
            prompt_version=self.p.version,
            example_ids=[ex.id for ex in examples],
            chunks=chunks,
            history_turns_used=len(history),
            token_estimate=sum(blocks.values()),
            block_tokens=blocks,
            trims=trims,
        )


_CODE_FENCE = re.compile(r"```.*?```", re.S)
_SHORT_REPLY = 120
_DIGEST_HINT = 50
_DIGEST_QUESTION = 40


def _clip(text: str, n: int) -> str:
    """去掉程式碼區塊、粗體與換行後取前 n 字。"""
    flat = re.sub(r"\s+", " ", _CODE_FENCE.sub("（程式片段）", text).replace("**", "")).strip()
    return flat if len(flat) <= n else flat[:n].rstrip() + "…"


def _shorten(t: Turn) -> Turn:
    from dataclasses import replace

    text = _CODE_FENCE.sub("（程式碼略）", t.assistant_text)
    if len(text) > _SHORT_REPLY:
        text = text[: _SHORT_REPLY - 2].rstrip() + "……"
    return replace(t, assistant_text=text)
