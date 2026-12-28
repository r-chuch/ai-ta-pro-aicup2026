"""檢索評估：Recall@k、MRR，以及消融實驗。

rag_gold.yaml 格式：
- id: G01
  question: 提交檔的 key 要怎麼寫？
  phase: submission            # 可省略
  expected:                    # 任一命中即算答對
    - doc: official-evalkit    # doc_id（自寫講義用 front matter 的 id，例如 methods-04）
      section: 3.1 檔案結構     # section_path 需包含的字串（可省略）
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from ai_ta.domain import Phase
from ai_ta.ports.vector_store import ScoredChunk
from ai_ta.rag.retriever import HybridRetriever, Mode


class GoldTarget(BaseModel):
    doc: str
    section: str = ""


class GoldItem(BaseModel):
    id: str
    question: str
    phase: Phase | None = None
    expected: list[GoldTarget]
    note: str = ""


class EvalRow(BaseModel):
    id: str
    hit_rank: int | None
    top: list[str] = Field(default_factory=list)


class EvalResult(BaseModel):
    label: str
    n: int
    recall_at: dict[int, float]
    mrr: float
    misses: list[str] = Field(default_factory=list)
    rows: list[EvalRow] = Field(default_factory=list)
    by_doc_type: dict[str, float] = Field(default_factory=dict)


def load_gold(path: Path) -> list[GoldItem]:
    return [GoldItem.model_validate(d) for d in yaml.safe_load(path.read_text(encoding="utf-8")) or []]


def is_hit(sc: ScoredChunk, targets: Sequence[GoldTarget]) -> bool:
    c = sc.chunk
    for t in targets:
        doc_ok = c.doc_id == t.doc or c.doc_id.endswith(":" + t.doc) or c.doc_id.startswith(t.doc + ":")
        if doc_ok and (not t.section or t.section in c.section_path):
            return True
    return False


async def evaluate(
    retriever: HybridRetriever,
    gold: Sequence[GoldItem],
    *,
    label: str = "",
    ks: Sequence[int] = (4, 8),
    mode: Mode | None = None,
    use_phase: bool = True,
    phase_boost: float | None = None,
    doc_types: dict[str, list[str]] | None = None,
) -> EvalResult:
    kmax = max(ks)
    rows: list[EvalRow] = []
    for g in gold:
        res = await retriever.search(g.question, phase=g.phase if use_phase else None, top_k=kmax, mode=mode,
                                     phase_boost=phase_boost)
        rank = next((i for i, sc in enumerate(res.chunks, start=1) if is_hit(sc, g.expected)), None)
        rows.append(EvalRow(id=g.id, hit_rank=rank,
                            top=[f"{sc.chunk.doc_id} › {sc.chunk.section_path.split(' > ')[-1]}"
                                 for sc in res.chunks[:3]]))
    n = len(rows) or 1
    recall = {k: round(sum(1 for r in rows if r.hit_rank and r.hit_rank <= k) / n, 3) for k in ks}
    mrr = round(sum(1 / r.hit_rank for r in rows if r.hit_rank) / n, 3)
    by_type: dict[str, list[int]] = {}
    if doc_types:
        for g, r in zip(gold, rows, strict=True):
            for t in {dt for tgt in g.expected for dt in doc_types.get(tgt.doc, [])}:
                by_type.setdefault(t, []).append(1 if r.hit_rank and r.hit_rank <= min(ks) else 0)
    return EvalResult(
        label=label, n=len(rows), recall_at=recall, mrr=mrr,
        misses=[r.id for r in rows if not r.hit_rank or r.hit_rank > min(ks)], rows=rows,
        by_doc_type={k: round(sum(v) / len(v), 3) for k, v in sorted(by_type.items())},
    )


def results_table(results: Sequence[EvalResult]) -> str:
    if not results:
        return ""
    ks = list(results[0].recall_at)
    head = "| 設定 | " + " | ".join(f"Recall@{k}" for k in ks) + " | MRR | 未命中 |"
    lines = [head, "|---" * (len(ks) + 3) + "|"]
    for r in results:
        lines.append(f"| {r.label} | " + " | ".join(f"{r.recall_at[k]:.3f}" for k in ks)
                     + f" | {r.mrr:.3f} | {', '.join(r.misses) or '—'} |")
    return "\n".join(lines)


def summary_dict(r: EvalResult) -> dict[str, Any]:
    return {"label": r.label, "n": r.n, "recall_at": r.recall_at, "mrr": r.mrr, "misses": r.misses,
            "by_doc_type": r.by_doc_type}
