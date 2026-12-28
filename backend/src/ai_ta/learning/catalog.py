"""讀取並檢查 knowledge/topics.yaml。欄位有錯時直接丟出 ValueError，說明是哪個主題的哪個欄位。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from ai_ta.domain import Phase, Solution, SolutionStep, Technique, Topic, TopicCatalog


def _strings(raw: Any, where: str, *, required: bool = True) -> tuple[str, ...]:
    if raw is None and not required:
        return ()
    if not isinstance(raw, list) or (not raw and required):
        raise ValueError(f"{where} 必須是非空的清單")
    return tuple(str(x).strip() for x in raw)


def _patterns(raw: Any, where: str) -> tuple[re.Pattern[str], ...]:
    out = []
    for p in _strings(raw, where):
        try:
            out.append(re.compile(p, re.IGNORECASE))
        except re.error as e:
            raise ValueError(f"{where} 的「{p}」不是正確的正規表示式：{e}") from e
    return tuple(out)


def _text(d: dict[str, Any], key: str, where: str) -> str:
    v = str(d.get(key) or "").strip()
    if not v:
        raise ValueError(f"{where} 缺少 {key}")
    return v


def _technique(d: dict[str, Any], where: str) -> Technique:
    where = f"{where}.techniques.{d.get('id', '?')}"
    return Technique(
        id=_text(d, "id", where), name=_text(d, "name", where), pick=_text(d, "pick", where),
        why=_text(d, "why", where), watch=_text(d, "watch", where), tried=_patterns(d.get("tried"), f"{where}.tried"),
        code_hint=str(d.get("code_hint") or "").strip(),
    )


def _solution(d: dict[str, Any], where: str) -> Solution:
    name = _text(d, "name", f"{where}.solutions")
    where = f"{where}.solutions.{name}"
    steps = tuple(SolutionStep(name=_text(s, "name", where), patterns=_patterns(s.get("any"), f"{where}.any"),
                               key=bool(s.get("key", False)))
                  for s in d.get("steps") or [])
    if len(steps) < 2:
        raise ValueError(f"{where} 至少要有 2 個步驟")
    return Solution(name=name, steps=steps)


def parse_topics(raw: dict[str, Any]) -> TopicCatalog:
    topics: list[Topic] = []
    for order, d in enumerate(raw.get("topics") or []):
        where = f"topics.yaml 的 {d.get('id', f'第 {order + 1} 個主題')}"
        techniques = tuple(_technique(t, where) for t in d.get("techniques") or [])
        if len(techniques) < 2:
            raise ValueError(f"{where} 至少要有 2 個 techniques（二選一的提問要用）")
        topics.append(Topic(
            id=_text(d, "id", where), title=_text(d, "title", where), phase=Phase(_text(d, "phase", where)),
            order=order, neighbors=frozenset(_strings(d.get("neighbors"), f"{where}.neighbors")),
            lectures=_strings(d.get("lectures"), f"{where}.lectures"),
            keywords=_strings(d.get("keywords"), f"{where}.keywords"),
            phrases=_strings(d.get("phrases"), f"{where}.phrases"),
            look_at=_text(d, "look_at", where), ask=_text(d, "ask", where), techniques=techniques,
            solutions=tuple(_solution(s, where) for s in d.get("solutions") or []),
            review_points=_strings(d.get("review_points"), f"{where}.review_points"),
        ))
    ids = [t.id for t in topics]
    if len(set(ids)) != len(ids):
        raise ValueError("topics.yaml 有重複的主題 id")
    for t in topics:
        unknown = t.neighbors - set(ids)
        if unknown:
            raise ValueError(f"topics.yaml 的 {t.id}.neighbors 有不存在的主題：{sorted(unknown)}")
    return TopicCatalog(tuple(topics))


def load_topics(path: Path) -> TopicCatalog:
    if not path.is_file():
        raise FileNotFoundError(f"找不到主題表：{path}")
    return parse_topics(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
