"""ReflectionService：每個 Phase 一篇反思，每次儲存都留一個新版本（作業 Stage 2：150–200 字）。

字數同時計兩種：中文字數（CJK 字元）與英文單字數。中文以中文字數為準，
所以兩種都顯示，任一種落在範圍內就算達標（可在設定 reflection 調整）。
"""

from __future__ import annotations

import hashlib
import re

from pydantic import BaseModel

from ai_ta.domain import Phase, new_id
from ai_ta.domain.errors import ValidationError as InputError
from ai_ta.ports.audit import AuditEventType, AuditLog
from ai_ta.ports.clock import Clock
from ai_ta.ports.repositories import Reflection, ReflectionRepository, TurnRepository

_CJK = re.compile(r"[㐀-䶿一-鿿豈-﫿]")
_EN_WORD = re.compile(r"[A-Za-z]+(?:['’-][A-Za-z]+)*|\d+(?:\.\d+)?")


def count_words(text: str) -> tuple[int, int]:
    """回傳 (中文字數, 英文單字數)。數字算一個英文單字。"""
    return len(_CJK.findall(text)), len(_EN_WORD.findall(text))


class ReflectionStatus(BaseModel):
    phase: Phase
    version: int
    cjk_chars: int
    en_words: int
    in_range: bool
    min_words: int
    max_words: int


class ReflectionService:
    def __init__(
        self,
        *,
        repo: ReflectionRepository,
        turns: TurnRepository,
        audit: AuditLog,
        clock: Clock,
        min_words: int = 150,
        max_words: int = 200,
    ) -> None:
        self.repo = repo
        self.turns = turns
        self.audit = audit
        self.clock = clock
        self.min_words = min_words
        self.max_words = max_words

    def in_range(self, cjk: int, en: int) -> bool:
        lo, hi = self.min_words, self.max_words
        return lo <= cjk <= hi or lo <= en <= hi or lo <= cjk + en <= hi

    def save(self, phase: Phase, text: str, linked_turn_ids: list[str] | None = None) -> Reflection:
        text = text.strip()
        if not text:
            raise InputError("反思內容是空的")
        links = list(dict.fromkeys(linked_turn_ids or []))
        for tid in links:
            self.turns.get(tid)  # 不存在就丟 NotFoundError
        latest = self.repo.latest(phase)
        cjk, en = count_words(text)
        r = Reflection(id=new_id(), phase=phase, version=(latest.version + 1) if latest else 1, text=text,
                       cjk_chars=cjk, en_words=en, linked_turn_ids=links, created_at=self.clock.now())
        self.repo.add_version(r)
        self.audit.append(AuditEventType.REFLECTION_SAVED, {
            "phase": phase.value, "version": r.version, "cjk_chars": cjk, "en_words": en,
            "text_sha256": hashlib.sha256(text.encode()).hexdigest(), "text": text, "linked_turn_ids": links,
        })
        return r

    def latest(self, phase: Phase) -> Reflection | None:
        return self.repo.latest(phase)

    def versions(self, phase: Phase) -> list[Reflection]:
        return self.repo.versions(phase)

    def status(self) -> list[ReflectionStatus | None]:
        out: list[ReflectionStatus | None] = []
        for ph in Phase:
            r = self.repo.latest(ph)
            out.append(None if r is None else ReflectionStatus(
                phase=ph, version=r.version, cjk_chars=r.cjk_chars, en_words=r.en_words,
                in_range=self.in_range(r.cjk_chars, r.en_words), min_words=self.min_words,
                max_words=self.max_words))
        return out
