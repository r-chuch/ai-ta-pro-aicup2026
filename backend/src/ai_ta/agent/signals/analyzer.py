"""判讀學生：合併用語規則、主題相似度與模型的第二意見，得出這一輪的 TurnSignals。

每個判斷都先看規則；規則沒有把握時才看其他依據；都不確定時選保守的答案
（當作求助、同一題、沒有卡住、沒有新想法），所以判斷失誤最多是晚一輪升級，不會提早給太多。
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from ai_ta.agent.signals import rules
from ai_ta.agent.signals.faq import FaqTitles
from ai_ta.agent.signals.topic_matcher import TopicMatcher, TopicScore
from ai_ta.domain import Effort, Intent, Relation, TopicCatalog, TurnSignals
from ai_ta.ports.llm import ChatMessage, GenerationOptions, LLMError, LLMProvider
from ai_ta.tutor.output_check.rule_based import copied_from_sources

log = logging.getLogger("ai_ta.agent")

RULES_TOPIC = "rules"
# 學生說了自己的做法之後，還想要什麼：想知道怎麼動手（how）、想確認對不對（check）、問原因（why）、沒有要問（none）
ASK_SCHEMA = {
    "type": "object",
    "properties": {"ask": {"type": "string", "enum": ["how", "check", "why", "none"]}},
    "required": ["ask"],
}
ASK_INSTRUCTION = """判斷學生這則訊息最後想要什麼。
- how：學生已經決定要做某件事，想知道怎麼動手，例如要怎麼寫、用什麼工具、步驟、範例，或過程要注意什麼。
- check：學生問自己的想法對不對、好不好、會不會有效。
- why：學生問原因或意思。
- none：只是在說明自己做了什麼、發現什麼，或打算做什麼，沒有要問的事。
只看學生有沒有開口問。"""
ASK_EXAMPLES = (
    ("我打算把學習率調低，請問設定檔要改哪裡？", "how"),
    ("我把學習率調低之後 loss 變穩了，準確率沒變。", "none"),
    ("我想把學習率調低，這樣會比較穩嗎？", "check"),
    ("我決定改用早停，想看一段簡單的例子。", "how"),
    ("我想先把早停拿掉，再跑一次比較看看。", "none"),
    ("加了早停以後分數反而低了，是什麼原因？", "why"),
    ("我想用三個模型投票，投票的部分能給我一點方向嗎？", "how"),
)
EFFORT_SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": ["none", "idea", "attempt"]},
        "quote": {"type": "string"},
    },
    "required": ["kind", "quote"],
}
EFFORT_EXAMPLES = (
    ("還是不懂，可以再說一次嗎？", {"kind": "none", "quote": ""}),
    ("驗證集要怎麼切比較好？", {"kind": "none", "quote": ""}),
    ("把容易混淆的兩類先合在一起，之後再分開，這樣行得通嗎",
     {"kind": "idea", "quote": "把容易混淆的兩類先合在一起，之後再分開"}),
    ("學習率降到一半之後 loss 比較穩，可是分數沒動",
     {"kind": "attempt", "quote": "學習率降到一半之後 loss 比較穩，可是分數沒動"}),
)


@dataclass(frozen=True)
class ThreadView:
    """判讀時需要知道的問題串資訊。"""

    thread_id: str
    title: str
    topic_id: str | None
    tier: int = 1
    is_open: bool = True
    efforts: tuple[str, ...] = ()  # 學生之前說過的想法與嘗試
    last_reply: str = ""


@dataclass(frozen=True)
class AnalyzerParams:
    topic_min_score: float = 0.60  # 低於此值視為沒有對應的主題
    switch_min_score: float = 0.66  # 換題至少要這麼確定
    switch_margin: float = 0.06  # 而且要比目前主題高出這麼多
    return_similarity: float = 0.82  # 和舊問題這麼像，就接續舊問題
    technique_min_score: float = 1.0  # 做法的分數到這裡，才算認得學生說的是哪一個做法
    technique_margin: float = 0.05  # 換到別的主題的做法時，至少要比目前主題的做法高這麼多
    continue_similarity: float = 0.75  # 問「還有別的做法嗎」時，和舊問題這麼像就接續
    faq_similarity: float = 0.80  # 和常見問題的標題這麼像，就當作查事實
    same_effort_ratio: float = 0.7  # 和先前說過的重複到這個比例，就不算新的
    llm_second_opinion: bool = True
    llm_min_chars: int = 8
    context_window: int = 6144  # 要和寫回覆時相同，否則 Ollama 每次都要重新載入模型


@dataclass
class _Trace:
    reasons: list[str] = field(default_factory=list)

    def add(self, text: str) -> None:
        self.reasons.append(text)


class StudentAnalyzer:
    def __init__(self, catalog: TopicCatalog, matcher: TopicMatcher, llm: LLMProvider | None = None,
                 params: AnalyzerParams | None = None, *, instruction: str = "",
                 faq: FaqTitles | None = None) -> None:
        """instruction：skills/analyze-student/SKILL.md 的內容；沒有給就不問模型。"""
        self.catalog = catalog
        self.matcher = matcher
        self.llm = llm
        self.params = params or AnalyzerParams()
        self.instruction = instruction
        self.faq = faq

    async def analyze(self, text: str, *, current: ThreadView | None = None, others: Sequence[ThreadView] = (),
                      force_new: bool = False, last_fact_topic: str | None = None) -> TurnSignals:
        """current：目前的問題串；others：還沒解決的其他問題串（最近的在前面）；last_fact_topic：上一輪查事實的主題。"""
        tr = _Trace()
        text = text.strip()
        ranked = await self.matcher.rank(text)
        best = ranked[0]
        matched = best.topic_id if best.score >= self.params.topic_min_score else None
        cur_topic = current.topic_id if current else None

        # 簡短的追問常常沒有主題詞，意圖判斷改用目前主題
        near = (matched, cur_topic, last_fact_topic)
        intent, why = (rules.detect_intent(text, topic_ids=near) or await self._like_faq(text)
                       or (Intent.HELP, "沒有特別的說法，當作求助"))
        fact = await self._fact_part(text, near) if intent is Intent.HELP else ""
        if fact and matched == RULES_TOPIC:  # 規則只能照文件說，沒有什麼好引導的
            intent, why = Intent.FACT, f"問的是比賽規則：{fact}"
        tr.add(f"意圖：{intent.value}（{why}）")

        effort, quote, src = await self._effort(text, intent)
        relation, return_to = await self._relation(text, ranked, matched, current, others, tr, intent, force_new,
                                                   progress=effort is not Effort.NONE)
        topic_id, score = self._topic(relation, matched, best, current, others, return_to)
        if intent is Intent.FACT and matched:
            topic_id = matched  # 中途查的事實記在它自己的主題
        wants_how, technique = rules.wants_how(text), ""
        if relation is not Relation.NEW and intent in (Intent.HELP, Intent.ANSWER) and topic_id:
            if not wants_how and effort is not Effort.NONE and intent is Intent.HELP and await self._asks_how(text):
                wants_how = True
                tr.add("想知道怎麼動手（模型判讀）")
            topic_id, technique = await self._technique(text, topic_id, effort, wants_how, relation, tr)
        if topic_id:
            tr.add(f"主題：{self.catalog.get(topic_id).title}（{score:.2f}）")

        effort_new = False
        if effort is not Effort.NONE:
            view = current if relation is Relation.SAME else next(
                (o for o in others if o.thread_id == return_to), None)
            effort_new = self._is_new(quote, view)
            label, seen = "想法" if effort is Effort.IDEA else "嘗試", "新的" if effort_new else "之前說過"
            tr.add(f"{label}：「{quote}」（{src}，{seen}）")

        # 「我上次卡在哪裡」「謝謝，懂了」裡的字眼不代表現在還卡著
        settled = intent in (Intent.CHAT, Intent.RECALL, Intent.REFLECT, Intent.RESOLVED, Intent.FACT)
        stuck = None if settled else rules.is_stuck(text)
        bad = rules.has_bad_result(text) and effort is Effort.ATTEMPT
        if stuck:
            tr.add(f"還卡著：「{stuck}」")
        return TurnSignals(
            intent=intent, relation=relation, topic_id=topic_id, topic_score=score, return_to=return_to,
            stuck=stuck is not None or bad, effort=effort, effort_quote=quote, effort_new=effort_new, bad_result=bad,
            wants_how=wants_how, technique=technique, how_question=rules.asked_how(text), fact_question=fact,
            reasons=tuple(tr.reasons),
        )

    async def _like_faq(self, text: str) -> tuple[Intent, str] | None:
        if self.faq is None or not rules.may_match_faq(text):
            return None
        title, score = await self.faq.nearest(text)
        return (Intent.FACT, f"和常見問題「{title}」很像") if score >= self.params.faq_similarity else None

    async def _fact_part(self, text: str, topic_ids: Sequence[str | None]) -> str:
        """求助的訊息裡夾帶的事實問題：先附上原文，再引導其餘的部分。"""
        for q in rules.questions_in(text):
            own = (await self.matcher.rank(q))[0]  # 夾帶的問題常常和整則訊息是不同主題
            near = (*topic_ids, own.topic_id if own.score >= self.params.topic_min_score else None)
            hit = rules.detect_intent(q, topic_ids=near) or await self._like_faq(q)
            if hit and hit[0] is Intent.FACT:
                return q
        return ""

    # ---- 換題 ----

    async def _relation(self, text: str, ranked: list[TopicScore], matched: str | None, current: ThreadView | None,
                        others: Sequence[ThreadView], tr: _Trace, intent: Intent,
                        force_new: bool, *, progress: bool) -> tuple[Relation, str | None]:
        """progress：學生這一則說了自己的想法或嘗試。"""
        if force_new:
            tr.add("換題：學生更正為新問題")
            return Relation.NEW, None
        said = rules.detect_relation(text)
        if said and said[0] is Relation.RETURN:
            target = self._return_target(ranked, matched, others)
            if target:
                tr.add(f"回到舊問題：{said[1]}")
                return Relation.RETURN, target.thread_id
        if current is None:
            # 新對話裡說「還有別的做法嗎」：之前問過很像的、或同主題還沒解決的問題，就接續那一題
            again = rules.sounds_like_continuing(text)
            target = await self._continued(text, matched, others) if again else None
            if target:
                tr.add(f"回到舊問題：{again}")
                return Relation.RETURN, target.thread_id
            tr.add("換題：目前沒有進行中的問題")
            return Relation.NEW, None
        if said and said[0] is Relation.NEW:
            tr.add(f"換題：{said[1]}")
            return Relation.NEW, None
        # 這些意圖說的都是目前的問題；查事實只是中途查資料，不離開目前的問題
        if intent in (Intent.RESOLVED, Intent.RECALL, Intent.REFLECT, Intent.CHAT, Intent.ANSWER):
            return Relation.SAME, None
        if intent is Intent.FACT:
            return Relation.SAME, None
        if current.topic_id is None:
            if matched is None or (said and said[0] is Relation.SAME):
                return Relation.SAME, None
            tr.add("換題：前一段對話沒有主題")
            return Relation.NEW, None
        if said and said[0] is Relation.SAME:
            tr.add(f"同一題：{said[1]}")
            return Relation.SAME, None
        if matched is None or self.catalog.adjacent(matched, current.topic_id):
            tr.add("同一題：主題相同、相鄰或不明確")
            return Relation.SAME, None
        cur_score = next(s.score for s in ranked if s.topic_id == current.topic_id)
        if ranked[0].score < self.params.switch_min_score or ranked[0].score - cur_score < self.params.switch_margin:
            title = self.catalog.get(matched).title
            tr.add(f"同一題：和「{title}」不夠接近（{ranked[0].score:.2f} 對 {cur_score:.2f}）")
            return Relation.SAME, None
        if rules.is_stuck(text) and not ranked[0].keywords:  # 「我不知道從哪裡開始查」：沒有說出新的主題
            tr.add("同一題：還在說卡住，沒有提到新的主題")
            return Relation.SAME, None
        # 先說自己做了什麼、打算怎麼做，是在回應剛才的引導。不看和這一題像不像：實測同一題和別題的相似度分不開
        if progress and rules.opens_with_statement(text):
            tr.add("同一題：在說自己的進度或下一步")
            return Relation.SAME, None
        for o in others:
            if o.topic_id == matched and await self.matcher.similarity(text, o.title) >= self.params.return_similarity:
                tr.add(f"回到舊問題：和「{o.title}」幾乎一樣")
                return Relation.RETURN, o.thread_id
        tr.add(f"換題：{self.catalog.get(current.topic_id).title} → {self.catalog.get(matched).title}")
        return Relation.NEW, None

    async def _technique(self, text: str, topic_id: str, effort: Effort, wants_how: bool, relation: Relation,
                         tr: _Trace) -> tuple[str, str]:
        """學生打算做、或正在問的是哪一個做法。做法屬於別的主題時，內容跟著換過去，但仍是同一題。
        只是回報做過的事（沒有問怎麼做）不找，免得把提到的詞當成下一步；沒有說出自己的做法也不找，
        否則「還是不知道怎麼做」會比到意思不相干的做法。"""
        if effort is Effort.NONE or (effort is Effort.ATTEMPT and not wants_how):
            return topic_id, ""
        p = self.params
        ranked = await self.matcher.techniques(text, topic_id)
        best, here = ranked[0], next((t for t in ranked if t.topic_id == topic_id), ranked[0])
        sure = best.score >= p.technique_min_score or best.technique.mentioned_in(text)
        if (relation is Relation.SAME and best.topic_id != topic_id and sure
                and best.score - here.score >= p.technique_margin):
            tr.add(f"延伸主題：學生說的做法是「{best.technique.pick}」（{best.score:.2f}）")
            return best.topic_id, best.technique.id
        return topic_id, here.technique.id if wants_how or here.score >= p.technique_min_score else ""

    async def _continued(self, text: str, matched: str | None, others: Sequence[ThreadView]) -> ThreadView | None:
        """先看和哪個舊問題最像：這種句子很短，只看主題容易認錯。"""
        scored = [(await self.matcher.similarity(text, o.title), o) for o in others]
        best = max(scored, key=lambda p: p[0], default=None)
        if best and best[0] >= self.params.continue_similarity:
            return best[1]
        return next((o for o in others if matched and o.topic_id == matched), None)

    @staticmethod
    def _return_target(ranked: list[TopicScore], matched: str | None,
                       others: Sequence[ThreadView]) -> ThreadView | None:
        if not others:
            return None
        if matched:
            same = next((o for o in others if o.topic_id == matched), None)
            if same:
                return same
            if ranked[0].keywords:  # 明確說了主題，但沒有那一題的紀錄：不要接到別的題目
                return None
        return others[0]

    @staticmethod
    def _topic(relation: Relation, matched: str | None, best: TopicScore, current: ThreadView | None,
               others: Sequence[ThreadView], return_to: str | None) -> tuple[str | None, float]:
        if relation is Relation.RETURN:
            return next((o.topic_id for o in others if o.thread_id == return_to), matched), best.score
        if relation is Relation.SAME and current and current.topic_id:
            return current.topic_id, best.score
        return matched, best.score

    # ---- 想法與嘗試 ----

    async def _effort(self, text: str, intent: Intent) -> tuple[Effort, str, str]:
        if intent in (Intent.CHAT, Intent.RECALL, Intent.REFLECT):
            return Effort.NONE, "", ""
        hit = rules.detect_effort(text)
        if hit:
            return hit.kind, hit.quote, "用語規則"
        p = self.params
        if (self.llm is None or not self.instruction or not p.llm_second_opinion or intent is not Intent.HELP
                or rules.substance(text) < p.llm_min_chars):
            return Effort.NONE, "", ""
        return await self._ask_model(text)

    async def _asks_how(self, text: str) -> bool:
        """用語規則沒認出來時，請模型看學生是不是想知道怎麼動手。"""
        if self.llm is None or not self.params.llm_second_opinion:
            return False
        messages = [ChatMessage(role="system", content=ASK_INSTRUCTION)]
        for user, answer in ASK_EXAMPLES:
            messages += [ChatMessage(role="user", content=user),
                         ChatMessage(role="assistant", content=json.dumps({"ask": answer}))]
        messages.append(ChatMessage(role="user", content=text[:400]))
        opts = GenerationOptions(temperature=0.0, max_tokens=20, context_window=self.params.context_window,
                                 json_schema=ASK_SCHEMA)
        try:
            return bool(json.loads((await self.llm.chat(messages, opts)).text)["ask"] == "how")
        except (LLMError, ValueError, KeyError, TypeError) as e:
            log.warning("提問判讀失敗，當作沒有問怎麼做：%s", e)
            return False

    async def _ask_model(self, text: str) -> tuple[Effort, str, str]:
        assert self.llm is not None
        messages = [ChatMessage(role="system", content=self.instruction)]
        for user, answer in EFFORT_EXAMPLES:
            messages += [ChatMessage(role="user", content=user),
                         ChatMessage(role="assistant", content=json.dumps(answer, ensure_ascii=False))]
        messages.append(ChatMessage(role="user", content=text[:400]))
        opts = GenerationOptions(temperature=0.0, max_tokens=160, context_window=self.params.context_window,
                                 json_schema=EFFORT_SCHEMA)
        try:
            data = json.loads((await self.llm.chat(messages, opts)).text)
            kind, quote = Effort(data["kind"]), str(data["quote"]).strip()
        except (LLMError, ValueError, KeyError, TypeError) as e:
            log.warning("想法判讀失敗，當作沒有想法：%s", e)
            return Effort.NONE, "", ""
        # 模型抄的句子一定要真的出現在訊息裡，否則不採用
        if kind is Effort.NONE or rules.substance(quote) < 5 or _flat(quote) not in _flat(text):
            return Effort.NONE, "", ""
        # 整句都是問題（「驗證集要怎麼切比較好？」）不是想法
        if re.search(r"(?:怎麼|如何|什麼|哪)[^，,]*[？?嗎呢]?\s*$", quote) and "，" not in quote:
            return Effort.NONE, "", ""
        return kind, quote[:200], "模型判讀"

    def _is_new(self, quote: str, view: ThreadView | None) -> bool:
        if view is None:
            return True
        ratio = self.params.same_effort_ratio
        if view.efforts and copied_from_sources(quote, view.efforts, 4)[2] >= ratio:
            return False
        # 只是把助教剛說的話重複一次，也不算自己的想法
        return not (view.last_reply and copied_from_sources(quote, (view.last_reply,), 6)[2] >= 0.9)


def _flat(s: str) -> str:
    return re.sub(r"[^0-9a-z一-鿿]", "", s.lower())
