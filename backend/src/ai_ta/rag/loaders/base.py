"""Loader 共用型別：把一份文件讀成多個 Section，再交給 chunking 切塊。"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, Field


class Section(BaseModel):
    doc_id: str
    doc_title: str
    doc_type: list[str]
    phases: list[str] = Field(default_factory=list)
    section_path: str  # 例如「競賽規則 > 測試資料與預測結果之處理」
    heading_level: int = 0
    parent_key: str = ""  # 合併小節時，只有同一個 parent 下的小節可以合併
    text: str
    atomic: bool = False  # True：一節一塊，不合併也不重疊（自寫講義、投影片）
    source_path: str = ""


class LoadedDoc(BaseModel):
    doc_id: str
    title: str
    doc_type: list[str]
    phases: list[str] = Field(default_factory=list)
    sections: list[Section]


class Loader(Protocol):
    def load(
        self, path: Path, *, doc_id: str, title: str | None, doc_type: list[str], phases: list[str]
    ) -> LoadedDoc: ...
