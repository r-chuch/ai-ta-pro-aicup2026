"""一輪對話的共用狀態（TurnContext）與 pipeline 依賴（TutorDeps）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from ai_ta.domain import Attempt, Phase, QuestionThread, Session, Turn, TurnKind
from ai_ta.ports.audit import AuditLog
from ai_ta.ports.clock import Clock
from ai_ta.ports.llm import GenerationOptions, LLMProvider
from ai_ta.ports.repositories import ThreadRepository, TurnRepository
from ai_ta.ports.vector_store import Chunk
from ai_ta.rag.retriever import RetrievalResult
from ai_ta.tutor.output_check import CheckResult, OutputChecker
from ai_ta.tutor.prompt_builder import BuiltPrompt
from ai_ta.tutor.prompt_registry import PromptRegistry
from ai_ta.tutor.tier_policy import TierDecision, TierPolicy
from ai_ta.tutor.token_budget import TokenBudget


@dataclass(frozen=True)
class TurnRequest:
    session_id: str
    thread_id: str
    kind: TurnKind
    text: str  # ask／followup 的問題；more_hints 可以是空字串
    thinking: str = ""
    phase: Phase | None = None


@dataclass(frozen=True)
class TutorParams:
    prompt_version: str = "v1"
    require_thinking: bool = True
    examples_in_prompt: int = 3
    history_turns: int = 2  # QueryBuilder 用：本問題串最近幾輪
    history_mode: str = "digest"  # messages | digest（PromptBuilder）
    context_placement: str = "system"  # system | user（PromptBuilder）
    generation: GenerationOptions = field(default_factory=GenerationOptions)
    max_retries: int = 2
    retry_mode: str = "regenerate"  # rewrite | regenerate（Remediator）
    retry_temperature: float = 0.7
    early_abort: bool = True
    fallback: str = "grounded"  # grounded | strip_code | template（Remediator）
    max_reply_chars: int = 600
    integrity_gate: bool = True  # integrity.yaml 的誠信規則（IntegrityGate）
    append_closing: bool = True  # 回覆沒有問句時補上層級的固定問句（tiers.yaml 的 closing）
    # Tier 2、3 另外查程式提示講義（Tier 2 只給流程架構，Tier 3 給整節）；
    # 相似度低於門檻就不用（這一題沒有合適的程式提示）
    code_hints: bool = True
    code_hint_min_confidence: float = 0.6
    budget: TokenBudget = field(default_factory=TokenBudget)


class Searcher(Protocol):
    async def search(self, query: str, *, phase: Phase | None = None, top_k: int | None = None,
                     code_hints: bool = False) -> RetrievalResult: ...


@dataclass
class TutorDeps:
    llm: LLMProvider
    retriever: Searcher | None
    prompts: PromptRegistry
    tier_policy: TierPolicy
    checker: OutputChecker
    threads: ThreadRepository
    turns: TurnRepository
    audit: AuditLog
    clock: Clock
    params: TutorParams


@dataclass
class TurnContext:
    request: TurnRequest
    turn_id: str
    session: Session
    thread: QuestionThread
    history: list[Turn]
    started_at: datetime
    t0: float
    phase: Phase = Phase.TASK
    tier_decision: TierDecision | None = None
    query: str = ""
    retrieval: RetrievalResult | None = None
    code_hint: Chunk | None = None  # Tier 2、3 找到的程式提示；Tier 3 時也是參考資料第 1 段
    prompt: BuiltPrompt | None = None
    options: GenerationOptions | None = None
    attempts: list[Attempt] = field(default_factory=list)
    final_text: str = ""
    final_check: CheckResult | None = None
    rewritten: bool = False
    fallback_used: bool = False
    gated: bool = False  # 閘門直接回覆、沒有呼叫模型
    gate_info: dict[str, str] = field(default_factory=dict)  # 哪個閘門：{"gate": "thinking"|"integrity", ...}
    stop: bool = False  # True：跳過其餘步驟，直接 Finalize
    turn: Turn | None = None
    trace: dict[str, Any] = field(default_factory=dict)

    @property
    def kind(self) -> TurnKind:
        return self.request.kind
