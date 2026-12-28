"""助教可以使用的工具。"""

from __future__ import annotations

from typing import Any, Protocol

from ai_ta.agent.tools.base import Tool, Toolbox
from ai_ta.agent.tools.submission import check_submission
from ai_ta.domain import Note, NoteSource, NoteType, Phase, Turn
from ai_ta.learning.brief import LearningReader
from ai_ta.learning.notebook import Notebook
from ai_ta.ports.llm import ToolSpec
from ai_ta.ports.repositories import TurnRepository
from ai_ta.ports.vector_store import Chunk
from ai_ta.rag.retriever import CODE_HINT, RetrievalResult
from ai_ta.tutor.hint_brief import HintMemory

TOOL_NAMES = ("kb_search", "kb_code_hint", "map_read", "map_write", "thread_history", "check_submission_json")


class KnowledgeBase(Protocol):
    async def search(self, query: str, *, phase: Phase | None = None, top_k: int | None = None) -> RetrievalResult: ...

    @property
    def chunks(self) -> dict[str, Chunk]: ...


def _schema(**props: str) -> dict[str, Any]:
    return {"type": "object", "properties": {k: {"type": "string", "description": v} for k, v in props.items()},
            "required": list(props)}


def build_toolbox(*, kb: KnowledgeBase, reader: LearningReader, notebook: Notebook, turns: TurnRepository) -> Toolbox:
    async def kb_search(query: str, *, phase: Phase | None = None, top_k: int | None = None) -> RetrievalResult:
        return await kb.search(query, phase=phase, top_k=top_k)

    async def kb_code_hint(name: str) -> Chunk | None:
        return next((c for c in kb.chunks.values()
                     if CODE_HINT in c.doc_type and c.section_path.split(" > ")[-1].strip() == name.strip()), None)

    async def map_read(topic_id: str | None = None, *, thread_id: str | None = None, resumed_from: str | None = None,
                       use_map: bool = True, question: str = "") -> HintMemory | str:
        """question 有值：整理成給學生看的回顧；沒有：整理成給提示用的記憶。"""
        if question:
            return reader.recall(question)
        return reader.memory(topic_id, thread_id=thread_id, resumed_from=resumed_from, use_map=use_map)

    async def map_write(topic_id: str, text: str, *, session_id: str | None = None, thread_id: str | None = None,
                        turn_id: str | None = None) -> Note:
        return notebook.add(topic_id, NoteType.REFLECTION, text, source=NoteSource.STUDENT, session_id=session_id,
                            thread_id=thread_id, turn_id=turn_id)

    async def thread_history(thread_id: str) -> list[Turn]:
        return turns.list_by_thread(thread_id)

    async def check_submission_json(text: str) -> list[str]:
        return check_submission(text)

    def describe_memory(m: HintMemory | str) -> str:
        if isinstance(m, str):
            return f"回顧 {len(m)} 字"
        return f"{len(m.efforts)} 個想法或嘗試、{len(m.hints)} 則提示"

    return Toolbox([
        Tool(ToolSpec(name="kb_search", description="查詢競賽規則、資料說明與講義，回傳相關段落",
                      parameters=_schema(query="要查的內容，用一句話描述")), kb_search,
             lambda r: f"{len(r.chunks)} 段，信心 {r.confidence:.2f}"),
        Tool(ToolSpec(name="kb_code_hint", description="取得某個做法的流程與程式提示（第 2、3 層使用）",
                      parameters=_schema(name="程式提示的小節名稱")), kb_code_hint,
             lambda c: c.section_path if c else "沒有對應的程式提示"),
        Tool(ToolSpec(name="map_read", description="讀取學生的學習地圖：試過的做法、給過的提示、還沒解決的問題",
                      parameters=_schema(question="想知道學生的什麼狀況")), map_read, describe_memory),
        Tool(ToolSpec(name="map_write", description="把學生的反思存成便利貼",
                      parameters=_schema(topic_id="主題代號", text="學生的原話")), map_write, lambda n: n.id),
        Tool(ToolSpec(name="thread_history", description="讀取這一題之前的對話",
                      parameters=_schema(thread_id="問題串代號")),
             thread_history, lambda ts: f"{len(ts)} 輪"),
        Tool(ToolSpec(name="check_submission_json", description="檢查提交檔 JSON 的格式",
                      parameters=_schema(text="學生貼上的 JSON")), check_submission_json,
             lambda p: f"{len(p)} 個問題"),
    ])
