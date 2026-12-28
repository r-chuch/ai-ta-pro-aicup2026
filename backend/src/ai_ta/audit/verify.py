"""重新計算整條雜湊鏈。可以驗證資料庫，也可以驗證匯出的 JSONL 檔（不需要資料庫）。"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from ai_ta.audit.hashchain import compute_hash, event_body
from ai_ta.ports.audit import GENESIS_HASH, AuditEvent


class VerifyReport(BaseModel):
    ok: bool
    count: int
    head_hash: str
    head_seq: int
    problems: list[str] = Field(default_factory=list)
    first_bad_seq: int | None = None


def _ts(ev: AuditEvent) -> str:
    return ev.ts.isoformat(timespec="milliseconds")


def verify_events(events: Iterable[AuditEvent], *, max_problems: int = 20) -> VerifyReport:
    prev = GENESIS_HASH
    expected_seq = 1
    count = 0
    problems: list[str] = []
    first_bad: int | None = None
    last_seq = 0
    for ev in events:
        count += 1
        bad = False
        if ev.seq != expected_seq:
            problems.append(f"seq {ev.seq}：預期 {expected_seq}（有事件被刪除或插入）")
            bad = True
        if ev.prev_hash != prev:
            problems.append(f"seq {ev.seq}：prev_hash 與前一筆的 hash 不符（鏈被打斷）")
            bad = True
        body = event_body(seq=ev.seq, ts=_ts(ev), type=ev.type, session_id=ev.session_id,
                          thread_id=ev.thread_id, turn_id=ev.turn_id, payload=ev.payload)
        recomputed = compute_hash(ev.prev_hash, body)
        if recomputed != ev.hash:
            problems.append(f"seq {ev.seq}：內容與 hash 不符（事件內容被修改）")
            bad = True
        if bad and first_bad is None:
            first_bad = ev.seq
        prev = ev.hash
        expected_seq = ev.seq + 1
        last_seq = ev.seq
        if len(problems) >= max_problems:
            problems.append("……問題太多，停止列出")
            break
    return VerifyReport(ok=not problems, count=count, head_hash=prev, head_seq=last_seq, problems=problems,
                        first_bad_seq=first_bad)


def read_jsonl_events(path: Path) -> tuple[dict[str, Any] | None, list[AuditEvent]]:
    """讀取匯出的 JSONL：第一行是 meta（kind=meta），其餘每行一個稽核事件。"""
    meta: dict[str, Any] | None = None
    events: list[AuditEvent] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        if obj.get("kind") == "meta":
            meta = obj
            continue
        events.append(AuditEvent.model_validate(obj))
    return meta, events


def verify_jsonl(path: Path) -> VerifyReport:
    meta, events = read_jsonl_events(path)
    report = verify_events(events)
    if meta and meta.get("head_hash") and meta["head_hash"] != report.head_hash:
        report.ok = False
        report.problems.append("檔頭記錄的 head_hash 與重新計算的結果不符")
    return report
