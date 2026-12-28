"""學習主題（knowledge/topics.yaml 的資料模型）。分層提示、輸出檢查與學習地圖共用。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ai_ta.domain.errors import NotFoundError
from ai_ta.domain.phases import Phase


@dataclass(frozen=True)
class Technique:
    """第 2、3 層可以給的一個技巧。"""

    id: str
    name: str
    pick: str  # 二選一時的簡短說法
    why: str
    watch: str
    tried: tuple[re.Pattern[str], ...] = ()  # 學生說過這些字 = 已經想到或試過
    code_hint: str = ""  # 程式提示講義的小節名稱；沒有就由模型自己寫範例

    def mentioned_in(self, text: str) -> bool:
        return self.pick in text or self.name in text or any(p.search(text) for p in self.tried)


@dataclass(frozen=True)
class SolutionStep:
    name: str
    patterns: tuple[re.Pattern[str], ...]
    key: bool = False  # 這一步是重點：改寫成提示時優先留給學生補

    def covered_by(self, code: str) -> bool:
        return any(p.search(code) for p in self.patterns)


@dataclass(frozen=True)
class Solution:
    """某一題「完整解答」的必要步驟。程式碼涵蓋全部步驟就算完整解答。"""

    name: str
    steps: tuple[SolutionStep, ...]

    def covered(self, code: str) -> tuple[SolutionStep, ...]:
        return tuple(s for s in self.steps if s.covered_by(code))


@dataclass(frozen=True)
class Topic:
    id: str
    title: str
    phase: Phase
    order: int  # 在整張路線圖上的順序（0 起算）
    neighbors: frozenset[str]
    lectures: tuple[str, ...]
    keywords: tuple[str, ...]
    phrases: tuple[str, ...]
    look_at: str
    ask: str
    techniques: tuple[Technique, ...]
    solutions: tuple[Solution, ...] = ()
    review_points: tuple[str, ...] = ()

    def technique(self, technique_id: str) -> Technique | None:
        return next((t for t in self.techniques if t.id == technique_id), None)


@dataclass(frozen=True)
class TopicCatalog:
    topics: tuple[Topic, ...]
    _by_id: dict[str, Topic] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_by_id", {t.id: t for t in self.topics})

    def __iter__(self):  # type: ignore[no-untyped-def]
        return iter(self.topics)

    def __len__(self) -> int:
        return len(self.topics)

    def get(self, topic_id: str) -> Topic:
        t = self._by_id.get(topic_id)
        if t is None:
            raise NotFoundError("主題", topic_id)
        return t

    def find(self, topic_id: str | None) -> Topic | None:
        return self._by_id.get(topic_id) if topic_id else None

    def adjacent(self, a: str, b: str) -> bool:
        """同一個主題或相鄰主題。"""
        if a == b:
            return True
        ta, tb = self._by_id.get(a), self._by_id.get(b)
        return bool((ta and b in ta.neighbors) or (tb and a in tb.neighbors))

    @property
    def solutions(self) -> tuple[Solution, ...]:
        return tuple(s for t in self.topics for s in t.solutions)
