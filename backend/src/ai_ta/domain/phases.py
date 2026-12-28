"""競賽流程階段（Phase）。

注意：Stage 1/2/3 是課程作業的階段，不進程式；程式裡的 Phase 指 AI CUP 競賽流程的五個階段。
"""

from __future__ import annotations

from enum import StrEnum


class Phase(StrEnum):
    TASK = "task"
    DATA = "data"
    MODELING = "modeling"
    SUBMISSION = "submission"
    REVIEW = "review"

    @property
    def label(self) -> str:
        return PHASE_LABELS[self]


PHASE_LABELS: dict[Phase, str] = {
    Phase.TASK: "任務理解",
    Phase.DATA: "資料",
    Phase.MODELING: "建模",
    Phase.SUBMISSION: "提交",
    Phase.REVIEW: "檢討",
}

# 檢索時各 Phase 優先的 doc_type。空集合代表全部同權重。
PHASE_DOC_TYPES: dict[Phase, frozenset[str]] = {
    Phase.TASK: frozenset({"task", "metric", "rules"}),
    Phase.DATA: frozenset({"data", "labels"}),
    Phase.MODELING: frozenset({"methods", "baseline"}),
    Phase.SUBMISSION: frozenset({"submission", "metric"}),
    Phase.REVIEW: frozenset(),
}
