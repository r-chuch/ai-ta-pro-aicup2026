"""知識庫索引：載入 → 切塊 → 嵌入 → 寫入向量庫與 chunks.jsonl。

- 依檔案 sha256 做增量重建，只重算有變的檔案；切塊參數或嵌入模型改變時整份重建。
- index_dir 內容：manifest.json、chunks.jsonl（BM25 與來源卡片用）、向量庫檔案。
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field

from ai_ta.ports.clock import Clock
from ai_ta.ports.embedding import EmbeddingProvider
from ai_ta.ports.vector_store import Chunk, VectorStore
from ai_ta.rag.chunking import ChunkParams, chunk_document
from ai_ta.rag.keyword import BM25Index
from ai_ta.rag.loaders import get_loader
from ai_ta.rag.sources import ResolvedSource, load_sources, resolve_sources
from ai_ta.rag.tokenizer import Tokenizer

# 切塊規則改變時要加一：文件內容沒變時增量更新會跳過，舊片段會留在索引裡。
# 2：常見問題一題一塊（loaders/markdown.py faq_item_spans）
MANIFEST_VERSION = 2


class DocEntry(BaseModel):
    doc_id: str
    title: str
    path: str
    sha256: str
    doc_type: list[str]
    phases: list[str] = Field(default_factory=list)
    loader: str
    chunk_ids: list[str]
    indexed_at: datetime

    @property
    def n_chunks(self) -> int:
        return len(self.chunk_ids)


class IndexManifest(BaseModel):
    version: int = MANIFEST_VERSION
    chunk_params: dict[str, float] = Field(default_factory=dict)
    embedding_model: str | None = None
    built_at: datetime | None = None
    docs: dict[str, DocEntry] = Field(default_factory=dict)


class IngestReport(BaseModel):
    added: list[str] = Field(default_factory=list)
    updated: list[str] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)
    unchanged: list[str] = Field(default_factory=list)
    n_docs: int = 0
    n_chunks: int = 0
    n_embedded: int = 0
    full_rebuild: bool = False
    elapsed_s: float = 0.0


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class KnowledgeIndex:
    """記憶體中的知識庫：片段 + BM25 + 向量庫。由 Indexer 建立，Retriever 讀取。"""

    def __init__(self, index_dir: Path | None, vector_store: VectorStore | None, tokenizer: Tokenizer) -> None:
        self.index_dir = index_dir
        self.vectors = vector_store
        self.bm25 = BM25Index(tokenizer)
        self.chunks: dict[str, Chunk] = {}
        self.manifest = IndexManifest()
        if index_dir is not None:
            self.load()

    @property
    def ready(self) -> bool:
        return bool(self.chunks)

    def _manifest_file(self) -> Path:
        assert self.index_dir is not None
        return self.index_dir / "manifest.json"

    def _chunks_file(self) -> Path:
        assert self.index_dir is not None
        return self.index_dir / "chunks.jsonl"

    def load(self) -> None:
        if self.index_dir is None or not self._manifest_file().exists():
            return
        self.manifest = IndexManifest.model_validate_json(self._manifest_file().read_text(encoding="utf-8"))
        self.chunks = {}
        if self._chunks_file().exists():
            for line in self._chunks_file().read_text(encoding="utf-8").splitlines():
                if line.strip():
                    c = Chunk.model_validate_json(line)
                    self.chunks[c.id] = c
        self.rebuild_keyword()

    def save(self) -> None:
        if self.index_dir is None:
            return
        self.index_dir.mkdir(parents=True, exist_ok=True)
        ordered = sorted(self.chunks.values(), key=lambda c: (c.doc_id, c.ord))
        self._chunks_file().write_text(
            "".join(json.dumps(c.model_dump(), ensure_ascii=False) + "\n" for c in ordered), encoding="utf-8"
        )
        self._manifest_file().write_text(self.manifest.model_dump_json(indent=2), encoding="utf-8")
        if self.vectors is not None:
            self.vectors.persist()

    def rebuild_keyword(self) -> None:
        self.bm25.build(sorted(self.chunks.values(), key=lambda c: (c.doc_id, c.ord)))

    def get(self, chunk_id: str) -> Chunk | None:
        return self.chunks.get(chunk_id)


class Indexer:
    def __init__(
        self,
        *,
        sources_file: Path,
        corpus_root: Path,
        index: KnowledgeIndex,
        embedder: EmbeddingProvider | None,
        params: ChunkParams,
        clock: Clock,
    ) -> None:
        self.sources_file = sources_file
        self.corpus_root = corpus_root
        self.index = index
        self.embedder = embedder
        self.params = params
        self.clock = clock

    def resolve(self) -> list[ResolvedSource]:
        return resolve_sources(load_sources(self.sources_file), self.corpus_root)

    def preview(self) -> list[tuple[ResolvedSource, list[Chunk]]]:
        """只載入與切塊，不嵌入（給 `ai-ta ingest --dry-run` 與測試用）。"""
        return [(rs, self._chunk(rs)) for rs in self.resolve()]

    def _chunk(self, rs: ResolvedSource) -> list[Chunk]:
        loader = get_loader(rs.spec.loader)
        doc = loader.load(rs.path, doc_id=rs.doc_id, title=rs.spec.title, doc_type=rs.spec.doc_type,
                          phases=rs.spec.phases)
        return chunk_document(doc, self.params)

    async def ingest(self, *, full: bool = False, progress: Callable[[str], None] | None = None) -> IngestReport:
        t0 = time.perf_counter()
        say = progress or (lambda _m: None)
        idx = self.index
        man = idx.manifest
        params_dict = {k: float(v) for k, v in asdict(self.params).items()}
        embed_model = self.embedder.model if self.embedder else None
        report = IngestReport()
        stale = (man.version != MANIFEST_VERSION or man.chunk_params != params_dict
                 or man.embedding_model != embed_model)
        if full or stale:
            report.full_rebuild = True
            for doc_id in list(man.docs):
                self._drop_doc(doc_id)
            man.docs = {}
            man.version = MANIFEST_VERSION  # 沒寫回的話，舊索引之後每次都會被當成過期、整份重建

        sources = self.resolve()
        live_ids = {rs.doc_id for rs in sources}
        for doc_id in [d for d in man.docs if d not in live_ids]:
            self._drop_doc(doc_id)
            report.removed.append(doc_id)

        for rs in sources:
            sha = file_sha256(rs.path)
            prev = man.docs.get(rs.doc_id)
            if prev and prev.sha256 == sha and all(cid in idx.chunks for cid in prev.chunk_ids):
                report.unchanged.append(rs.doc_id)
                continue
            chunks = self._chunk(rs)
            if prev:
                self._drop_doc(rs.doc_id)
            say(f"切塊 {rs.doc_id}：{len(chunks)} 塊")
            if self.embedder is not None and idx.vectors is not None and chunks:
                say(f"嵌入 {rs.doc_id}（{self.embedder.model}）…")
                vecs = await self.embedder.embed([c.embed_text() for c in chunks])
                idx.vectors.upsert(chunks, vecs)
                report.n_embedded += len(chunks)
            for c in chunks:
                idx.chunks[c.id] = c
            try:
                rel = rs.path.relative_to(self.corpus_root.resolve()).as_posix()
            except ValueError:
                rel = str(rs.path)
            man.docs[rs.doc_id] = DocEntry(
                doc_id=rs.doc_id,
                title=chunks[0].doc_title if chunks else (rs.spec.title or rs.path.stem),
                path=rel,
                sha256=sha,
                doc_type=rs.spec.doc_type if not chunks else chunks[0].doc_type,
                phases=chunks[0].phases if chunks else rs.spec.phases,
                loader=rs.spec.loader,
                chunk_ids=[c.id for c in chunks],
                indexed_at=self.clock.now(),
            )
            (report.updated if prev else report.added).append(rs.doc_id)

        if n_orphans := self._drop_orphans():
            say(f"清掉 {n_orphans} 個不屬於任何文件的舊片段")
        man.chunk_params = params_dict
        man.embedding_model = embed_model
        man.built_at = self.clock.now()
        idx.rebuild_keyword()
        idx.save()
        report.n_docs = len(man.docs)
        report.n_chunks = len(idx.chunks)
        report.elapsed_s = round(time.perf_counter() - t0, 2)
        return report

    def _drop_doc(self, doc_id: str) -> None:
        # 依清單記的片段編號刪，不能用文件編號比對：整理過的文件會用檔頭的 id 當片段的 doc_id，
        # 跟來源清單的編號不同，比對不到就會把改寫前的片段留在索引裡
        entry = self.index.manifest.docs.pop(doc_id, None)
        self._delete(set(entry.chunk_ids) if entry else set())

    def _drop_orphans(self) -> int:
        """清掉不屬於任何文件的片段（例如舊版程式更新文件時留下的）。"""
        idx = self.index
        owned = {cid for d in idx.manifest.docs.values() for cid in d.chunk_ids}
        stored = set(idx.chunks) | (idx.vectors.ids() if idx.vectors is not None else set())
        self._delete(stored - owned)
        return len(stored - owned)

    def _delete(self, chunk_ids: set[str]) -> None:
        for cid in chunk_ids:
            self.index.chunks.pop(cid, None)
        if self.index.vectors is not None:
            self.index.vectors.delete(chunk_ids)
