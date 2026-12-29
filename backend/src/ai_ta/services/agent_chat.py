"""AgentChatService：每一輪對話的流程控制（docs/實作計畫.md 第 4.2 節）。

誠信檢查 → 判讀學生 → 規劃技能 → 決定層級 → 回覆與輸出檢查 → 寫入判讀、狀態與學習地圖。
學生只有一個輸入框；是不是新問題、第幾層都由這裡決定。
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator, Callable
from dataclasses import asdict, dataclass, replace
from typing import Any

from ai_ta.agent import direct
from ai_ta.agent.planner import Plan, Planner
from ai_ta.agent.signals import rules
from ai_ta.agent.signals.analyzer import StudentAnalyzer, ThreadView
from ai_ta.agent.steps import ReplyTools, agent_steps
from ai_ta.agent.tools import Toolbox
from ai_ta.agent.tools.submission import check_submission
from ai_ta.agent.turn import AgentTurn
from ai_ta.domain import (
    Effort,
    HintTier,
    Intent,
    LinkType,
    Note,
    QuestionThread,
    Relation,
    Session,
    SignalRecord,
    ThreadState,
    Topic,
    TopicCatalog,
    Turn,
    TurnKind,
    TurnSignals,
)
from ai_ta.domain.errors import ValidationError as InputError
from ai_ta.learning.brief import LearningReader
from ai_ta.learning.recorder import LearningRecorder, TurnNotes
from ai_ta.ports.audit import AuditEventType, AuditLog
from ai_ta.ports.clock import Clock
from ai_ta.ports.repositories import LearningRepository, SessionRepository, ThreadRepository, TurnRepository
from ai_ta.services.chat import ChatService, QueueSink, SSEEvent
from ai_ta.services.errors import to_user_error
from ai_ta.tutor.context import TurnContext, TurnRequest, TutorDeps
from ai_ta.tutor.events import EventSink, NullSink
from ai_ta.tutor.integrity import IntegrityHit, SemanticIntegrity, find_violation, still_asking
from ai_ta.tutor.pipeline import TutorPipeline
from ai_ta.tutor.tier_policy import TierDecision, decide, next_state

log = logging.getLogger("ai_ta.agent")
MAX_TEXT = 4000
MAX_OTHERS = 8
SESSION_TITLE_CHARS = 24
UTILITY = frozenset({Intent.CHAT, Intent.RECALL, Intent.REFLECT})
_CHOICE = re.compile(
    r"^\s*(?:那|嗯|好)?[，, ]*(?:我)?(?:想|要|會)?(?:先)?(?:選|試|用|做)?\s*(?:方法|選項|第)?\s*"
    r"([ABab]|[一二12](?=個|種|$|[，,。 ])|前者|後者)(?![A-Za-z0-9])")


@dataclass(frozen=True)
class AgentParams:
    max_tool_calls: int = 3
    use_map: bool = True  # 學習地圖開／關（評估用）：關閉時助教只知道這次對話的內容


@dataclass(frozen=True)
class AgentResult:
    session: Session
    thread: QuestionThread
    turn: Turn
    signals: SignalRecord
    notes: tuple[Note, ...]
    trace: dict[str, Any]


@dataclass(frozen=True)
class Runtime:
    """會隨設定或模型切換而改變的元件；每一輪開始時取一次，進行中的回覆不受切換影響。"""

    analyzer: StudentAnalyzer
    planner: Planner
    reply: ReplyTools
    deps: TutorDeps
    integrity: SemanticIntegrity
    params: AgentParams


class AgentChatService:
    def __init__(
        self, *, chat: ChatService, sessions: SessionRepository, threads: ThreadRepository, turns: TurnRepository,
        learning: LearningRepository, audit: AuditLog, clock: Clock, catalog: TopicCatalog, toolbox: Toolbox,
        reader: LearningReader, recorder: LearningRecorder, runtime: Callable[[], Runtime],
        is_busy: Callable[[], bool] = lambda: False,
    ) -> None:
        self.chat = chat
        self.sessions = sessions
        self.threads = threads
        self.turns = turns
        self.learning = learning
        self.audit = audit
        self.clock = clock
        self.catalog = catalog
        self.toolbox = toolbox
        self.reader = reader
        self.recorder = recorder
        self._runtime = runtime
        self._is_busy = is_busy
        self._lock = asyncio.Lock()  # 單機單人：同時只處理一輪，避免兩則訊息搶同一題的狀態
        self._tasks: set[asyncio.Task[None]] = set()

    # ---- 對外 ----

    async def send(self, text: str, *, session_id: str | None = None, sink: EventSink | None = None,
                   force_new: bool = False, corrects: str | None = None) -> AgentResult:
        text = text.strip()
        if not text:
            raise InputError("訊息不能是空的")
        if len(text) > MAX_TEXT:
            raise InputError(f"訊息最多 {MAX_TEXT} 字，目前 {len(text)} 字")
        async with self._lock:
            return await self._handle(text, session_id, sink or NullSink(), force_new, corrects)

    async def as_new_question(self, turn_id: str, *, sink: EventSink | None = None) -> AgentResult:
        """學生更正「這是新問題」：還原舊題的狀態，隱藏這一輪的便利貼，再當成新問題重新回答。"""
        async with self._lock:
            turn = self._undo(turn_id)
            return await self._handle(turn.user_text, turn.session_id, sink or NullSink(), True, turn_id)

    def check_correctable(self, turn_id: str) -> Turn:
        turn = self.turns.get(turn_id)
        rec = self.learning.get_signals(turn_id)
        latest = self._latest_turn(turn.session_id)
        if rec is None or rec.relation == Relation.NEW.value:
            raise InputError("這一輪本來就是新問題，不需要更正")
        if latest is None or latest.id != turn_id:
            raise InputError("只能更正最新的一輪")
        if not self.threads.get(turn.thread_id).is_open:
            raise InputError("這一題已經結束，直接問新的問題就可以")
        return turn

    # ---- SSE ----

    async def stream(self, run: Callable[[EventSink], Any], *, trace: bool = False) -> AsyncIterator[SSEEvent]:
        """run 收到 sink 後執行一輪。用戶端中途斷線時，這一輪仍在背景跑完並寫入紀錄。"""
        queue: asyncio.Queue[SSEEvent | None] = asyncio.Queue()
        sink = QueueSink(queue, trace=trace)

        async def runner() -> None:
            try:
                if self._is_busy() or self._lock.locked():
                    await sink.emit("status", {"phase": "queued"})
                res: AgentResult = await run(sink)
                await sink.emit("trace", {"turn": {k: v for k, v in res.trace.items() if k != "attempts"}})
                await sink.emit("done", {"turn_id": res.turn.id, "session_id": res.session.id})
            except Exception as e:  # 轉成 SSE error 事件，並留下稽核紀錄
                err = to_user_error(e)
                if err.code == "internal_error":
                    log.exception("agent turn failed")
                self.audit.append(AuditEventType.TURN_FAILED, {"code": err.code, "message": err.message})
                await sink.emit("error", {"code": err.code, "message": err.message, "hint": err.hint})
            finally:
                await queue.put(None)

        task = asyncio.create_task(runner())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        while (item := await queue.get()) is not None:
            yield item

    async def wait_idle(self) -> None:
        if self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    # ---- 一輪的流程 ----

    async def _handle(self, text: str, session_id: str | None, sink: EventSink, force_new: bool,
                      corrects: str | None) -> AgentResult:
        rt = self._runtime()
        session = self.sessions.get(session_id) if session_id else self.chat.create_session(title=_title(text))
        current, others = self._views(session, all_sessions=rt.params.use_map)
        latest = self._latest_turn(session.id)
        reflecting = self._awaiting_reflection(latest)
        if reflecting is not None and current is not None:  # 剛解決一題：其他沒解決的問題先不算「目前這一題」
            others, current = [current, *others], None

        hit = await self._violation(rt, text, latest)
        signals = (TurnSignals(intent=Intent.VIOLATION, relation=Relation.SAME, reasons=(f"誠信規則：{hit.matched}",))
                   if hit else await self._analyze(rt, text, current, others, force_new, reflecting, latest))
        plan = (Plan("", signals=signals, reason="違反競賽規則") if hit else await rt.planner.plan(text, signals))
        signals = plan.signals or signals
        if signals.intent is Intent.RESOLVED and current is None:
            signals = replace(signals, intent=Intent.CHAT)
            plan = Plan("", signals=signals, reason="目前沒有進行中的問題")

        thread, state, opened = self._thread_for(session, text, signals, plan, current)
        decision = self._decide(signals, state, thread, plan)
        topic = self.catalog.find(signals.topic_id) or self.catalog.find(state.topic_id)
        tools = self.toolbox.session(rt.reply.skills[plan.skill].tools if plan.skill else (),
                                     max_calls=rt.params.max_tool_calls)
        turn = AgentTurn(text=text, signals=signals, state=state, decision=decision, plan=plan, topic=topic,
                         tools=tools, use_map=rt.params.use_map, previous_text=latest.user_text if latest else "")
        guide = self.catalog.find(current.topic_id) if current else None
        if signals.intent is Intent.FACT and current and guide and (topic is None or guide.id != topic.id):
            turn.guide_topic = guide.title
        reflection = await self._direct_reply(turn, hit, guide, reflecting)

        await sink.emit("thread", {"session_id": session.id, "session_title": session.title, "thread_id": thread.id,
                                   "opened": opened, "title": thread.title,
                                   "topic": topic.id if topic else None})
        req = TurnRequest(session_id=session.id, thread_id=thread.id,
                          kind=TurnKind.FOLLOWUP if self.turns.next_seq(thread.id) > 1 else TurnKind.ASK, text=text,
                          phase=thread.phase)
        ctx = await TutorPipeline(rt.deps, agent_steps(turn, rt.reply)).run(req, session=session, thread=thread,
                                                                           sink=sink)
        return await self._finish(ctx, turn, session, sink, opened, reflection, corrects)

    async def _violation(self, rt: Runtime, text: str, latest: Turn | None) -> IntegrityHit | None:
        rules_ = rt.deps.prompts.get(rt.deps.params.prompt_version).integrity
        hit = find_violation(rules_, text) or await rt.integrity.find(text)
        if hit is None and latest is not None and latest.gate == "integrity":
            refused = next((r for r in rules_ if r.id == (latest.params or {}).get("rule")), None)
            hit = still_asking(refused, text) if refused else None
        return hit

    async def _analyze(self, rt: Runtime, text: str, current: ThreadView | None, others: list[ThreadView],
                       force_new: bool, reflecting: Topic | None, latest: Turn | None) -> TurnSignals:
        picked = self._picked_choice(text, current)
        signals = await rt.analyzer.analyze(text, current=current, others=others, force_new=force_new,
                                            last_fact_topic=self._fact_topic(latest))
        if picked and signals.intent is Intent.HELP:
            # 回答二選一：學生只說「A」也知道他選了什麼；後面的括號是系統補的說明
            quote = signals.effort_quote or text
            return replace(signals, relation=Relation.SAME, topic_id=current.topic_id if current else None,
                           effort=signals.effort if signals.effort is Effort.ATTEMPT else Effort.IDEA,
                           effort_new=True, effort_quote=f"{quote}（{picked}）",
                           reasons=(*signals.reasons, f"回答二選一：{picked}"))
        # 剛解決一題、被請求寫重點之後，用敘述句回答就當作反思
        if (reflecting is not None and not force_new and signals.intent is Intent.HELP and not signals.stuck
                and not re.search(r"[？?]\s*$|怎麼|如何|為什麼", text) and rules.substance(text) >= 4
                and (rules.detect_relation(text) or (None,))[0] not in (Relation.NEW, Relation.RETURN)):
            return replace(signals, intent=Intent.REFLECT, relation=Relation.SAME, topic_id=reflecting.id,
                           effort=Effort.NONE, effort_quote="",
                           reasons=(*signals.reasons, f"寫下「{reflecting.title}」的重點"))
        return signals

    def _picked_choice(self, text: str, current: ThreadView | None) -> str | None:
        if current is None or not (m := _CHOICE.match(text)):
            return None
        topic = self.catalog.find(current.topic_id)
        records = self.learning.list_signals(current.thread_id)
        if topic is None or not records or records[-1].rule != "R8":
            return None
        options = [t for tid in records[-1].technique.split(",") if (t := topic.technique(tid))]
        i = 0 if m.group(1).lower() in ("a", "一", "1", "前者") else 1
        return options[i].name if i < len(options) else None

    # ---- 問題串 ----

    def _views(self, session: Session, *, all_sessions: bool = True) -> tuple[ThreadView | None, list[ThreadView]]:
        """目前進行中的問題（這個對話最近一次用到、還沒結束的），以及其他還沒解決的問題。"""
        states = {s.thread_id: s for s in self.learning.list_states() if s.kind == "guide"}
        open_threads = [t for t in self.threads.list_all() if t.is_open and t.id in states
                        and (all_sessions or t.session_id == session.id)]
        turns = {t.id: self.turns.list_by_thread(t.id) for t in open_threads}
        open_threads = [t for t in open_threads if turns[t.id]]
        open_threads.sort(key=lambda t: turns[t.id][-1].created_at, reverse=True)

        def view(t: QuestionThread) -> ThreadView:
            records = self.learning.list_signals(t.id)
            replies = [x.assistant_text for x in turns[t.id] if x.assistant_text]
            # 討論可能已經延伸到別的主題，接下來的「還是不懂」要接在最近談的那個
            latest = next((r.topic_id for r in reversed(records)
                           if r.topic_id and r.rule not in ("", "R1", "R2")), None)
            return ThreadView(thread_id=t.id, title=t.title, topic_id=latest or states[t.id].topic_id,
                              tier=int(t.current_tier),
                              efforts=tuple(r.effort_quote for r in records if r.effort_quote),
                              last_reply=replies[-1] if replies else "")

        mine = next((t for t in open_threads if t.session_id == session.id), None)
        others = [view(t) for t in open_threads if t is not mine][:MAX_OTHERS]
        return (view(mine) if mine else None), others

    def _latest_turn(self, session_id: str) -> Turn | None:
        turns = [x for t in self.threads.list_by_session(session_id) for x in self.turns.list_by_thread(t.id)]
        return max(turns, key=lambda x: x.created_at) if turns else None

    def _fact_topic(self, latest: Turn | None) -> str | None:
        """上一輪是查事實時，它的主題。"""
        rec = self.learning.get_signals(latest.id) if latest else None
        return rec.topic_id if rec and rec.intent == Intent.FACT.value else None

    def _awaiting_reflection(self, latest: Turn | None) -> Topic | None:
        rec = self.learning.get_signals(latest.id) if latest else None
        return self.catalog.find(rec.topic_id) if rec and rec.rule == "R3" else None

    def _thread_for(self, session: Session, text: str, s: TurnSignals, plan: Plan,
                    current: ThreadView | None) -> tuple[QuestionThread, ThreadState, bool]:
        """決定這一輪屬於哪個問題串；需要時開新的。回傳 (問題串, 狀態, 是不是新開的)。"""
        utility = s.intent in UTILITY or plan.skill == "check-submission" or (
            s.intent is Intent.VIOLATION and current is None)
        if utility:
            return self._open(session, text, s, "utility")
        if s.relation is Relation.RETURN and s.return_to:
            old = self.threads.get(s.return_to)
            old_state = self.learning.get_state(old.id) or ThreadState(old.id, topic_id=s.topic_id)
            if old.session_id == session.id:
                return old, old_state, False
            # 舊對話的問題：在這個對話開一個接續的問題串，沿用原本的層級
            self.chat.close_thread(old.id, resolved=False, note="在新的對話接續")
            title = old.title
            t = self.chat.open_thread(session.id, question=title, phase=old.phase)
            t = t.with_tier(HintTier(old.current_tier))
            self.threads.update(t)
            state = replace(old_state, thread_id=t.id, resumed_from=old.id)
            self.learning.save_state(state, self.clock.now())
            return t, state, True
        if current is not None and s.relation is Relation.SAME:
            t = self.threads.get(current.thread_id)
            return t, self.learning.get_state(t.id) or ThreadState(t.id, topic_id=current.topic_id), False
        return self._open(session, text, s, "fact" if s.intent is Intent.FACT else "guide")

    def _open(self, session: Session, text: str, s: TurnSignals, kind: str) -> tuple[QuestionThread, ThreadState, bool]:
        topic = self.catalog.find(s.topic_id)
        if topic is None and kind == "guide":  # 「那這樣要怎麼做？」接在剛查完的事實後面：沿用那個主題
            topic = self.catalog.find(self._fact_topic(self._latest_turn(session.id)))
        phase = topic.phase if topic else session.current_phase
        t = self.chat.open_thread(session.id, question=text, phase=phase)
        state = ThreadState(t.id, topic_id=topic.id if topic else None, kind=kind)
        self.learning.save_state(state, self.clock.now())
        return t, state, True

    @staticmethod
    def _decide(s: TurnSignals, state: ThreadState, thread: QuestionThread, plan: Plan) -> TierDecision:
        tier = thread.current_tier
        if s.intent in UTILITY or plan.skill == "check-submission":
            reason = {Intent.CHAT: "招呼或道謝，不影響層級", Intent.RECALL: "回顧學習歷程，不影響層級",
                      Intent.REFLECT: "記錄反思，不影響層級"}.get(s.intent, "檢查格式，不影響層級")
            return TierDecision(tier, tier, reason, "", "")
        return decide(s, state, tier)

    # ---- 不需要模型的回覆 ----

    async def _direct_reply(self, t: AgentTurn, hit: IntegrityHit | None, guide: Topic | None,
                            reflecting: Topic | None) -> str:
        """設定由程式組成的回覆；要記錄反思時回傳反思內容。"""
        s = t.signals
        if hit is not None:
            t.direct_reply, t.gate = hit.rule.reply, {"gate": "integrity", "rule": hit.rule.id, "matched": hit.matched}
        elif t.plan.skill == "check-submission":
            problems = (await t.tools.call("check_submission_json", text=t.text)
                        if t.tools.can("check_submission_json") else check_submission(t.text))
            t.direct_reply, t.gate = direct.submission_reply(problems), {"style": "submission"}
        elif s.intent is Intent.CHAT:
            t.direct_reply, t.gate = direct.chat_reply(t.text, guide), {"style": "chat"}
        elif s.intent is Intent.RECALL and not t.use_map:
            t.direct_reply, t.gate = direct.RECALL_WITHOUT_MAP, {"style": "recall"}
        elif s.intent is Intent.RECALL:
            t.direct_reply, t.gate = await t.tools.call("map_read", question=t.text), {"style": "recall"}
        elif s.intent is Intent.RESOLVED:
            t.direct_reply = direct.resolved_reply(t.text, t.topic, s.effort_quote)
            t.gate = {"style": "resolved"}
        elif s.intent is Intent.REFLECT:
            text = rules.reflection_text(t.text)
            topic = guide or reflecting or t.topic
            t.gate = {"style": "reflect"}
            if rules.meaningful(text) < 4:
                t.direct_reply = direct.REFLECTION_EMPTY
            elif topic is None:
                t.direct_reply = direct.REFLECTION_NO_TOPIC
            else:
                t.topic = topic
                t.direct_reply = direct.reflection_saved(text, topic)
                return text
        return ""

    # ---- 收尾 ----

    async def _finish(self, ctx: TurnContext, t: AgentTurn, session: Session, sink: EventSink, opened: bool,
                      reflection: str, corrects: str | None) -> AgentResult:
        turn = ctx.turn
        assert turn is not None
        s, now = t.signals, self.clock.now()
        decision = t.decision
        if decision.changed and int(turn.tier) != int(decision.tier):  # 沒有給出新一層的提示，就不算升級
            decision = replace(decision, tier=decision.previous,
                               reason=f"{decision.reason}（沒有合適的素材，層級先不變）")
        thread = ctx.thread

        notes: list[Note] = []
        if reflection and t.topic is not None:
            owner = self._reflection_owner(session, t.topic.id) or thread.id
            earlier = self.learning.list_notes(user_id=self.recorder.notebook.user_id, thread_id=owner)
            note = await t.tools.call("map_write", topic_id=t.topic.id, text=reflection, session_id=session.id,
                                      thread_id=owner, turn_id=turn.id)
            if earlier:  # 反思接在這一題最後一張便利貼後面
                self.recorder.notebook.link(earlier[-1], note, LinkType.NEXT)
            notes.append(note)
        elif t.topic is not None and t.state.kind != "utility":
            notes = await self.recorder.record(self._note_content(t, ctx, opened), s, turn,
                                               resumed_from=t.state.resumed_from)

        after = next_state(t.state, s, decision)
        record = SignalRecord(
            turn_id=turn.id, thread_id=thread.id, intent=s.intent.value, relation=s.relation.value,
            topic_id=t.topic.id if t.topic else None, stuck=s.stuck,
            effort=s.effort.value if s.effort_new else Effort.NONE.value,
            effort_quote=s.effort_quote if s.effort_new else "", tier_before=int(decision.previous),
            tier_after=int(decision.tier), rule=decision.rule, reason=decision.reason,
            approach=decision.approach, technique=",".join(t.technique_ids), skill=t.plan.skill,
            tools=tuple(x["tool"] for x in t.tools.log), corrects_turn_id=corrects,
            detail={"why": list(s.reasons), "style": t.style or t.gate.get("style", ""),
                    "state_before": asdict(t.state), "opened": opened,
                    "bad_result": s.bad_result, "tool_calls": t.tools.log})
        self.learning.add_signals(record, now)
        self.learning.save_state(after, now)
        thread = self._close_if_done(thread, t.state.kind, decision)
        self._name_session(session, t, opened)

        await sink.emit("notes", {"notes": [asdict(n) for n in notes], "topic": record.topic_id,
                                  "thread": {"id": thread.id, "status": thread.status.value,
                                             "current_tier": int(thread.current_tier),
                                             "needs_help": after.needs_help}})
        return AgentResult(session=session, thread=thread, turn=turn, signals=record, notes=tuple(notes),
                           trace=ctx.trace)

    @staticmethod
    def _note_content(t: AgentTurn, ctx: TurnContext, opened: bool) -> TurnNotes:
        assert t.topic is not None
        s = t.signals
        question = ""
        vague = s.effort is not Effort.NONE or rules.substance(t.text) < 6  # 說得出哪裡不懂才記
        if (opened and s.relation is Relation.NEW) or (s.stuck and not vague):
            question = t.text
        tier = None if s.intent is Intent.FACT else int(ctx.turn.tier) if ctx.turn else None
        return TurnNotes(topic_id=t.topic.id, question=question[:300], hint=t.hint_note, hint_tier=tier)

    def _reflection_owner(self, session: Session, topic_id: str) -> str | None:
        """反思要接在哪一題的便利貼後面：這個對話裡同主題（或談到這個主題）最近的一題。"""
        states = {s.thread_id: s for s in self.learning.list_states()}
        mine = [t for t in self.threads.list_by_session(session.id)
                if (st := states.get(t.id)) and st.kind == "guide" and (st.topic_id == topic_id or any(
                    r.topic_id == topic_id and r.rule != "R2" for r in self.learning.list_signals(t.id)))]
        return max(mine, key=lambda t: t.opened_at).id if mine else None

    def _close_if_done(self, thread: QuestionThread, kind: str, decision: TierDecision) -> QuestionThread:
        if decision.rule == "R3":
            return self.chat.close_thread(thread.id, resolved=True, note="學生表示已經解決")
        if kind in ("fact", "utility"):
            return self.chat.close_thread(thread.id, resolved=True, note="不需要後續引導")
        return self.threads.get(thread.id)

    def _name_session(self, session: Session, t: AgentTurn, opened: bool) -> None:
        """用第一個真正的問題當對話標題（一開始可能只是打招呼）。"""
        guide = [x for x in self.threads.list_by_session(session.id)
                 if (st := self.learning.get_state(x.id)) and st.kind != "utility"]
        if opened and t.state.kind != "utility" and len(guide) == 1:
            self.chat.update_session(session.id, title=_title(t.text), phase=guide[0].phase)

    # ---- 更正換題 ----

    def _undo(self, turn_id: str) -> Turn:
        turn = self.check_correctable(turn_id)
        rec = self.learning.get_signals(turn_id)
        assert rec is not None
        before = rec.detail["state_before"]
        assert isinstance(before, dict)
        now = self.clock.now()
        thread = self.threads.get(turn.thread_id)
        self.threads.update(thread.with_tier(HintTier(rec.tier_before)))
        self.learning.save_state(replace(ThreadState(**before), corrected=True), now)
        for n in self.learning.list_notes(user_id=session_user(self.sessions, turn), turn_id=turn_id):
            self.recorder.notebook.update(n.id, hidden=True)
        self.audit.append(AuditEventType.TOPIC_CORRECTED,
                          {"tier_restored": rec.tier_before, "rule": rec.rule, "text": turn.user_text},
                          session_id=turn.session_id, thread_id=turn.thread_id, turn_id=turn_id)
        return turn


def session_user(sessions: SessionRepository, turn: Turn) -> str:
    return sessions.get(turn.session_id).user_id


def _title(text: str) -> str:
    t = " ".join(text.split())
    return t if len(t) <= SESSION_TITLE_CHARS else t[: SESSION_TITLE_CHARS - 1] + "…"
