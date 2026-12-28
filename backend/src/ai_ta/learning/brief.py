"""助教怎麼讀學習地圖（docs/實作計畫.md 第 8.4 節）：整理試過的做法、給過的提示和上次停在哪裡，並回答「我卡在哪」。

全部由紀錄組成，不經過模型，所以內容一定和實際紀錄相符。
"""

from __future__ import annotations

import re

from ai_ta.domain import (
    Effort,
    Note,
    NoteType,
    QuestionThread,
    SignalRecord,
    ThreadState,
    ThreadStatus,
    Topic,
    TopicCatalog,
    TopicStatus,
)
from ai_ta.learning.progress import TopicProgress, all_progress
from ai_ta.ports.repositories import LearningRepository, ThreadRepository
from ai_ta.tutor.hint_brief import HintMemory, PastEffort

QUOTE_CHARS = 40
MAX_TOPICS = 3


def clip(text: str, n: int = QUOTE_CHARS) -> str:
    t = " ".join(text.split())
    return t if len(t) <= n else t[:n].rstrip("，,、。；; ") + "…"


class LearningReader:
    def __init__(self, repo: LearningRepository, threads: ThreadRepository, catalog: TopicCatalog,
                 user_id: str) -> None:
        self.repo = repo
        self.threads = threads
        self.catalog = catalog
        self.user_id = user_id

    # ---- 給提示用的記憶 ----

    def memory(self, topic_id: str | None, *, thread_id: str | None, resumed_from: str | None = None,
               use_map: bool = True) -> HintMemory:
        """這一題的紀錄；use_map 時再加上同一主題在其他對話留下的紀錄（放在前面，因為比較舊）。"""
        efforts: list[PastEffort] = []
        given: list[tuple[int, str]] = []
        hints: list[str] = []
        earlier = self._other_threads(topic_id, thread_id) if use_map and topic_id else []
        if resumed_from and resumed_from not in {t.id for t, _ in earlier}:
            earlier.append((self.threads.get(resumed_from), ThreadState(resumed_from, topic_id=topic_id)))
        for t, _ in earlier:
            self._collect(self.repo.list_signals(t.id), efforts, given)
        if thread_id:
            self._collect(self.repo.list_signals(thread_id), efforts, given)
        if topic_id:
            for n in self.repo.list_notes(user_id=self.user_id, topic_id=topic_id):
                if not use_map and n.thread_id not in (thread_id, resumed_from):
                    continue
                if n.type is NoteType.HINT and n.tier is not None:
                    hints.append(clip(n.text))
                elif n.turn_id is None and n.type in (NoteType.IDEA, NoteType.ATTEMPT):  # 學生自己加的便利貼
                    efforts.append(PastEffort(Effort(n.type.value), n.text))
        unresolved = [t for t, _ in earlier if t.status is not ThreadStatus.RESOLVED]
        return HintMemory(efforts=tuple(efforts), given=tuple(given), hints=tuple(dict.fromkeys(hints)),
                          last_stop=self.last_stop(unresolved[-1]) if unresolved else "")

    def _other_threads(self, topic_id: str, thread_id: str | None) -> list[tuple[QuestionThread, ThreadState]]:
        out = [(self.threads.get(s.thread_id), s) for s in self.repo.list_states()
               if s.topic_id == topic_id and s.kind == "guide" and s.thread_id != thread_id]
        return sorted(out, key=lambda p: p[0].opened_at)

    @staticmethod
    def _collect(records: list[SignalRecord], efforts: list[PastEffort], given: list[tuple[int, str]]) -> None:
        for r in records:
            if r.effort != Effort.NONE.value and r.effort_quote:
                efforts.append(PastEffort(Effort(r.effort), r.effort_quote))
            given.extend((r.tier_after, tid) for tid in r.technique.split(",") if tid)

    def last_stop(self, thread: QuestionThread) -> str:
        """「上次你問「……」，試過「……」，我提示到第 2 層」。"""
        records = self.repo.list_signals(thread.id)
        quote = next((r.effort_quote for r in reversed(records) if r.effort == Effort.ATTEMPT.value), "")
        idea = next((r.effort_quote for r in reversed(records) if r.effort == Effort.IDEA.value), "")
        parts = [f"你問「{clip(thread.title)}」"]
        if quote:
            parts.append(f"試過「{clip(quote)}」")
        elif idea:
            parts.append(f"想到「{clip(idea)}」")
        parts.append(f"提示到第 {int(thread.current_tier)} 層")
        return "，".join(parts)

    # ---- 回顧 ----

    def progress(self) -> dict[str, TopicProgress]:
        return all_progress(self.catalog, self.repo.list_notes(user_id=self.user_id), self.threads.list_all(),
                            self.repo.list_states())

    def recall(self, question: str) -> str:
        """回答「我上次卡在哪」「我學到什麼」「我試過哪些做法」。"""
        progress = self.progress()
        started = [t for t in self.catalog if progress[t.id].status is not TopicStatus.NOT_STARTED]
        if not started:
            return ("學習地圖上還沒有紀錄。你可以先問一個最近卡住的問題，我會把你的想法和試過的做法記下來。\n\n"
                    "**你現在最想先解決哪一件事？**")
        started.sort(key=lambda t: str(progress[t.id].last_at or ""), reverse=True)
        if re.search(r"試過|做過|嘗試", question):
            body = self._tried(started)
        elif re.search(r"學到|學會|學了|重點|反思|心得", question):
            body = self._learned(started, progress)
        else:
            body = self._stuck(started, progress)
        return body

    def _notes(self, topic: Topic, *types: NoteType) -> list[Note]:
        return [n for n in self.repo.list_notes(user_id=self.user_id, topic_id=topic.id) if n.type in types]

    def _tried(self, topics: list[Topic]) -> str:
        rows = [(t, self._notes(t, NoteType.ATTEMPT)) for t in topics]
        lines = [f"- **{t.title}**：" + "；".join(f"「{clip(n.text)}」" for n in ns[-3:]) for t, ns in rows if ns]
        if not lines:
            return ("地圖上還沒有你實際試過的做法，只有想法和提問。\n\n"
                    "**你打算先動手試哪一個？做完把結果告訴我。**")
        return "你試過的做法有這些：\n\n" + "\n".join(lines[:MAX_TOPICS + 1]) + "\n\n**哪一個的結果和你預期的不一樣？**"

    def _learned(self, topics: list[Topic], progress: dict[str, TopicProgress]) -> str:
        done = [t for t in topics if progress[t.id].status in (TopicStatus.RESOLVED, TopicStatus.REFLECTED)]
        reflections = [(t, self._notes(t, NoteType.REFLECTION)) for t in topics]
        lines = [f"- **{t.title}**：「{clip(ns[-1].text, 60)}」" for t, ns in reflections if ns]
        noted = {t.id for t, ns in reflections if ns}
        lines += [f"- **{t.title}**：已經解決，還沒寫下重點" for t in done if t.id not in noted]
        if not lines:
            return self._stuck(topics, progress, intro="還沒有標示為解決的主題。")
        ask = next((t.title for t in done if t.id not in noted), "")
        tail = f"**要不要替「{ask}」寫下一句重點？**" if ask else "**這些重點裡，哪一個對你目前的做法影響最大？**"
        return "目前整理到的重點：\n\n" + "\n".join(lines[:5]) + f"\n\n{tail}"

    def _stuck(self, topics: list[Topic], progress: dict[str, TopicProgress], intro: str = "") -> str:
        lines = []
        first = ""
        for t in topics:
            p = progress[t.id]
            if not p.open_threads:
                continue
            thread = max((self.threads.get(i) for i in p.open_threads), key=lambda x: x.opened_at)
            flag = "（需要協助）" if p.status is TopicStatus.NEEDS_HELP else ""
            lines.append(f"- **{t.title}**{flag}：{self.last_stop(thread)}")
            first = first or t.title
        if not lines:
            done = "、".join(t.title for t in topics
                             if progress[t.id].status in (TopicStatus.RESOLVED, TopicStatus.REFLECTED))
            text = f"目前沒有卡住的問題{f'，已經解決：{done}' if done else ''}。"
            return f"{text}\n\n**接下來想先看哪一個主題？**"
        head = f"{intro}還沒解決的有這些：" if intro else "你還沒解決的問題有這些："
        return f"{head}\n\n" + "\n".join(lines[:MAX_TOPICS]) + f"\n\n**要先接續「{first}」嗎？**"
