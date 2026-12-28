"""把 domain 物件轉成 JSON 友善的 dict。"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi.encoders import jsonable_encoder

from ai_ta.domain import QuestionThread, Session, Turn


def _enc(obj: Any) -> dict[str, Any]:
    out: dict[str, Any] = jsonable_encoder(asdict(obj))
    return out


def session_json(s: Session) -> dict[str, Any]:
    return _enc(s)


def thread_json(t: QuestionThread, turns: list[Turn] | None = None) -> dict[str, Any]:
    d = _enc(t)
    d["current_tier"] = int(t.current_tier)
    if turns is not None:
        d["turn_count"] = len(turns)
        d["max_tier"] = max((int(x.tier) for x in turns), default=1)
    return d


def turn_json(t: Turn, *, trace: bool = False) -> dict[str, Any]:
    d = _enc(t)
    d["tier"] = int(t.tier)
    d["gate"] = t.gate
    if not trace:
        d.pop("attempts", None)
        d.pop("params", None)
    return d
