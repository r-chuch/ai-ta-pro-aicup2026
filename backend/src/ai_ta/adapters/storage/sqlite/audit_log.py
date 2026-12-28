"""SQLite 稽核紀錄：只能新增（trigger 拒絕 UPDATE／DELETE），以雜湊鏈串接。

append 在同一個交易裡讀取最後一筆並寫入新的一筆；程序內再用鎖序列化，確保鏈不分岔（單機單程序）。
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from typing import Any

from sqlalchemy import Engine, text

from ai_ta.adapters.storage.sqlite.db import iso, parse_dt
from ai_ta.audit.hashchain import compute_hash, event_body, normalize_payload
from ai_ta.ports.audit import GENESIS_HASH, AuditEvent, AuditFilter
from ai_ta.ports.clock import Clock


class SqliteAuditLog:
    def __init__(self, engine: Engine, clock: Clock) -> None:
        self._engine = engine
        self._clock = clock
        self._lock = threading.Lock()

    def append(
        self,
        type: str,
        payload: dict[str, Any] | None = None,
        *,
        session_id: str | None = None,
        thread_id: str | None = None,
        turn_id: str | None = None,
    ) -> AuditEvent:
        etype = getattr(type, "value", type)
        data = normalize_payload(payload)
        with self._lock, self._engine.begin() as conn:
            row = conn.execute(text("SELECT seq, hash FROM audit_events ORDER BY seq DESC LIMIT 1")).first()
            seq = (row[0] + 1) if row else 1
            prev = row[1] if row else GENESIS_HASH
            ts = self._clock.now()
            ts_s = iso(ts)
            assert ts_s is not None
            body = event_body(seq=seq, ts=ts_s, type=etype, session_id=session_id, thread_id=thread_id,
                              turn_id=turn_id, payload=data)
            h = compute_hash(prev, body)
            conn.execute(
                text(
                    "INSERT INTO audit_events (seq, ts, type, session_id, thread_id, turn_id, payload_json, "
                    "prev_hash, hash) VALUES (:seq, :ts, :type, :sid, :tid, :uid, :payload, :prev, :hash)"
                ),
                {"seq": seq, "ts": ts_s, "type": etype, "sid": session_id, "tid": thread_id, "uid": turn_id,
                 "payload": json.dumps(data, ensure_ascii=False), "prev": prev, "hash": h},
            )
        return AuditEvent(seq=seq, ts=ts, type=etype, session_id=session_id, thread_id=thread_id, turn_id=turn_id,
                          payload=data, prev_hash=prev, hash=h)

    def iter_events(self, flt: AuditFilter | None = None) -> Iterator[AuditEvent]:
        where: list[str] = []
        params: dict[str, Any] = {}
        if flt:
            if flt.session_id:
                where.append("session_id = :sid")
                params["sid"] = flt.session_id
            if flt.thread_id:
                where.append("thread_id = :tid")
                params["tid"] = flt.thread_id
            if flt.types:
                where.append("type IN (" + ",".join(f":t{i}" for i in range(len(flt.types))) + ")")
                params.update({f"t{i}": t for i, t in enumerate(flt.types)})
            if flt.since_seq:
                where.append("seq > :since")
                params["since"] = flt.since_seq
        sql = "SELECT seq, ts, type, session_id, thread_id, turn_id, payload_json, prev_hash, hash FROM audit_events"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY seq"
        with self._engine.connect() as conn:
            rows = conn.execute(text(sql), params).all()
        for r in rows:
            yield AuditEvent(seq=r[0], ts=parse_dt(r[1]), type=r[2], session_id=r[3], thread_id=r[4],  # type: ignore[arg-type]
                             turn_id=r[5], payload=json.loads(r[6]), prev_hash=r[7], hash=r[8])

    def head(self) -> AuditEvent | None:
        with self._engine.connect() as conn:
            r = conn.execute(text("SELECT seq FROM audit_events ORDER BY seq DESC LIMIT 1")).first()
        if not r:
            return None
        return next(self.iter_events(AuditFilter(since_seq=r[0] - 1)), None)

    def count(self) -> int:
        with self._engine.connect() as conn:
            return int(conn.execute(text("SELECT COUNT(*) FROM audit_events")).scalar_one())
