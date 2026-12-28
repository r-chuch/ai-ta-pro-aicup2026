"""一輪 agent 對話的工作狀態：判讀結果、層級決定、規劃，以及各步驟填入的素材。"""

from __future__ import annotations

from dataclasses import dataclass, field

from ai_ta.agent.planner.base import Plan
from ai_ta.agent.tools import ToolSession
from ai_ta.domain import ThreadState, Topic, TurnSignals
from ai_ta.ports.vector_store import ScoredChunk
from ai_ta.rag.retriever import RetrievalResult
from ai_ta.tutor.hint_brief import HintBrief, HintMemory
from ai_ta.tutor.output_check import SourceRef
from ai_ta.tutor.tier_policy import TierDecision


@dataclass
class AgentTurn:
    text: str
    signals: TurnSignals
    state: ThreadState  # 這一輪開始前的狀態
    decision: TierDecision
    plan: Plan
    topic: Topic | None
    tools: ToolSession
    use_map: bool = True
    direct_reply: str = ""  # 有值時由程式直接回覆，不呼叫模型
    gate: dict[str, str] = field(default_factory=dict)
    guide_topic: str = ""  # 中途查事實時，學生原本在做的主題
    previous_text: str = ""  # 這個對話上一輪學生說的話；接著問的事實要合在一起查
    # 以下由各步驟填入
    memory: HintMemory = field(default_factory=HintMemory)
    brief: HintBrief | None = None
    retrieval: RetrievalResult | None = None
    fact_chunk: ScoredChunk | None = None  # 訊息裡夾帶的事實問題，對應的文件段落
    code_hint: SourceRef | None = None
    style: str = ""
    hint_note: str = ""  # 貼到學習地圖的那一句提示
    technique_ids: tuple[str, ...] = ()  # 這一輪給出的技巧
