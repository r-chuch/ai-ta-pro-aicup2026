"""雜湊鏈：hash = sha256(prev_hash ‖ canonical_json(event))；第一筆的 prev_hash 為 64 個 0。

canonical_json：key 排序、無多餘空白、UTF-8（不跳脫中文）。
事件內容 = seq、ts、type、session_id、thread_id、turn_id、payload。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from ai_ta.ports.audit import GENESIS_HASH


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def normalize_payload(payload: dict[str, Any] | None) -> dict[str, Any]:
    """先經過一次 JSON 往返，讓寫入前後的雜湊計算一致（tuple → list、Enum → 值……）。"""
    if not payload:
        return {}
    data: dict[str, Any] = json.loads(json.dumps(payload, ensure_ascii=False, default=_default, allow_nan=False))
    return data


def _default(o: Any) -> Any:
    if isinstance(o, datetime):
        return o.isoformat()
    if hasattr(o, "value"):
        return o.value
    if hasattr(o, "model_dump"):
        return o.model_dump(mode="json")
    if isinstance(o, set | frozenset):
        return sorted(o)
    raise TypeError(f"無法序列化 {type(o).__name__}")


def event_body(
    *,
    seq: int,
    ts: str,
    type: str,
    session_id: str | None,
    thread_id: str | None,
    turn_id: str | None,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return {
        "seq": seq,
        "ts": ts,
        "type": type,
        "session_id": session_id,
        "thread_id": thread_id,
        "turn_id": turn_id,
        "payload": payload,
    }


def compute_hash(prev_hash: str, body: dict[str, Any]) -> str:
    h = hashlib.sha256()
    h.update(prev_hash.encode("ascii"))
    h.update(canonical_json(body).encode("utf-8"))
    return h.hexdigest()


__all__ = ["GENESIS_HASH", "canonical_json", "compute_hash", "event_body", "normalize_payload"]
