"""向量資料庫與關鍵字索引介面，以及兩者共用的片段資料結構。"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, Field


class Chunk(BaseModel):
    """知識庫的一個片段。id 是內容雜湊，重建索引時保持穩定。"""

    id: str
    doc_id: str
    doc_title: str
    doc_type: list[str]
    phases: list[str] = Field(default_factory=list)
    section_path: str
    ord: int
    text: str
    source_path: str = ""

    @property
    def char_len(self) -> int:
        return len(self.text)

    def embed_text(self) -> str:
        """嵌入時在內文前加上「〔文件名〕〔章節路徑〕」，讓片段自帶上下文（§9.3）。"""
        return f"〔{self.doc_title}〕〔{self.section_path}〕\n{self.text}"


class ScoredChunk(BaseModel):
    chunk: Chunk
    score: float
    rank: int = 0
    sources: dict[str, float] = Field(default_factory=dict)  # 各檢索器的原始分數（追蹤面板用）


@runtime_checkable
class VectorStore(Protocol):
    def upsert(self, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]) -> None: ...

    def delete(self, chunk_ids: Collection[str]) -> None: ...

    def search(self, vector: Sequence[float], k: int) -> list[ScoredChunk]: ...

    def ids(self) -> set[str]: ...

    def persist(self) -> None: ...

    def count(self) -> int: ...


@runtime_checkable
class KeywordIndex(Protocol):
    def build(self, chunks: Sequence[Chunk]) -> None: ...

    def search(self, query: str, k: int) -> list[ScoredChunk]: ...

    def count(self) -> int: ...
