"""Pipeline 步驟。新增功能 = 新增一個步驟，或替換步驟的實作，不用改 pipeline 本體。"""

from ai_ta.tutor.steps.base import TurnStep
from ai_ta.tutor.steps.check import GenerateAndCheckStep
from ai_ta.tutor.steps.finalize import FinalizeStep
from ai_ta.tutor.steps.integrity_gate import IntegrityGateStep
from ai_ta.tutor.steps.phase import PhaseResolveStep
from ai_ta.tutor.steps.prompt import PromptBuildStep
from ai_ta.tutor.steps.query import QueryBuildStep
from ai_ta.tutor.steps.record import RecordInputStep
from ai_ta.tutor.steps.retrieve import RetrieveStep, source_cards
from ai_ta.tutor.steps.thinking_gate import ThinkingGateStep
from ai_ta.tutor.steps.tier import TierResolveStep


def default_steps() -> list[TurnStep]:
    return [
        RecordInputStep(),
        PhaseResolveStep(),
        IntegrityGateStep(),
        ThinkingGateStep(),
        TierResolveStep(),
        QueryBuildStep(),
        RetrieveStep(),
        PromptBuildStep(),
        GenerateAndCheckStep(),
        FinalizeStep(),
    ]


__all__ = [
    "FinalizeStep",
    "GenerateAndCheckStep",
    "IntegrityGateStep",
    "PhaseResolveStep",
    "PromptBuildStep",
    "QueryBuildStep",
    "RecordInputStep",
    "RetrieveStep",
    "ThinkingGateStep",
    "TierResolveStep",
    "TurnStep",
    "default_steps",
    "source_cards",
]
