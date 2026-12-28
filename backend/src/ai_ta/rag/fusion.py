"""Reciprocal Rank Fusion（RRF）與 Phase 加權。"""

from __future__ import annotations

from collections.abc import Sequence

from ai_ta.domain import PHASE_DOC_TYPES, Phase
from ai_ta.ports.vector_store import ScoredChunk


def rrf(result_lists: Sequence[Sequence[ScoredChunk]], k: int = 60) -> list[ScoredChunk]:
    fused: dict[str, ScoredChunk] = {}
    for results in result_lists:
        for r, sc in enumerate(results, start=1):
            cur = fused.get(sc.chunk.id)
            if cur is None:
                cur = ScoredChunk(chunk=sc.chunk, score=0.0, sources={})
                fused[sc.chunk.id] = cur
            cur.score += 1.0 / (k + r)
            cur.sources.update(sc.sources)
    out = sorted(fused.values(), key=lambda x: -x.score)
    for i, sc in enumerate(out, start=1):
        sc.rank = i
        sc.sources["rrf"] = sc.score
    return out


def phase_matches(sc: ScoredChunk, phase: Phase | None) -> bool:
    if phase is None:
        return False
    preferred = PHASE_DOC_TYPES[phase]
    if not preferred:
        return False
    return bool(preferred & set(sc.chunk.doc_type)) or phase.value in sc.chunk.phases


def apply_phase_boost(results: list[ScoredChunk], phase: Phase | None, boost: float) -> list[ScoredChunk]:
    if phase is None or boost == 1.0:
        return results
    for sc in results:
        if phase_matches(sc, phase):
            sc.score *= boost
            sc.sources["phase_boost"] = boost
    results.sort(key=lambda x: -x.score)
    for i, sc in enumerate(results, start=1):
        sc.rank = i
    return results
