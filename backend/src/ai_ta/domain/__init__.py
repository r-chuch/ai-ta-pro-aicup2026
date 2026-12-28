"""領域層：純 Python，不 import 任何第三方框架。"""

from ai_ta.domain.errors import DomainError, NotFoundError, ThreadClosedError, TierLimitReachedError
from ai_ta.domain.models import (
    Attempt,
    QuestionThread,
    RetrievedRef,
    Session,
    ThreadStatus,
    Turn,
    TurnKind,
    new_id,
)
from ai_ta.domain.notes import (
    NOTE_LABELS,
    STATUS_LABELS,
    LinkType,
    Note,
    NoteLink,
    NoteSource,
    NoteType,
    TopicStatus,
)
from ai_ta.domain.phases import PHASE_DOC_TYPES, PHASE_LABELS, Phase
from ai_ta.domain.signals import Effort, Intent, Relation, SignalRecord, ThreadState, TurnSignals
from ai_ta.domain.tiers import TIER_LABELS, HintTier
from ai_ta.domain.topics import Solution, SolutionStep, Technique, Topic, TopicCatalog

__all__ = [
    "NOTE_LABELS",
    "PHASE_DOC_TYPES",
    "PHASE_LABELS",
    "STATUS_LABELS",
    "TIER_LABELS",
    "Attempt",
    "DomainError",
    "Effort",
    "HintTier",
    "Intent",
    "LinkType",
    "NotFoundError",
    "Note",
    "NoteLink",
    "NoteSource",
    "NoteType",
    "Phase",
    "QuestionThread",
    "Relation",
    "RetrievedRef",
    "Session",
    "SignalRecord",
    "Solution",
    "SolutionStep",
    "Technique",
    "ThreadClosedError",
    "ThreadState",
    "ThreadStatus",
    "TierLimitReachedError",
    "Topic",
    "TopicCatalog",
    "TopicStatus",
    "Turn",
    "TurnKind",
    "TurnSignals",
    "new_id",
]
