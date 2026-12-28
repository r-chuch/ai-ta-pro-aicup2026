"""SQLite 連線與 schema 遷移。

遷移採最簡單的版本號做法：migrations/NNNN_*.sql 依序套用，版本記在 PRAGMA user_version。
（Alembic 對 SQLite trigger 的支援不好，而且本專案只有單機 SQLite；見 docs/adr/ADR-0005-sqlite-migrations.md）
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.pool import StaticPool

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def make_engine(url: str) -> Engine:
    memory = url.endswith(":memory:") or url.endswith("://")
    if not memory:
        path = Path(url.split("///", 1)[1])
        path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool if memory else None,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn: Any, _rec: Any) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        if not memory:
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

    migrate(engine)
    return engine


def _split_sql(sql: str) -> list[str]:
    """依分號切開，但 CREATE TRIGGER ... BEGIN ... END; 要整段保留。"""
    sql = re.sub(r"--[^\n]*", "", sql)
    out, buf, in_trigger = [], [], False
    for line in sql.splitlines():
        if not line.strip():
            continue
        buf.append(line)
        upper = line.upper()
        if "CREATE TRIGGER" in upper:
            in_trigger = True
        if in_trigger:
            if re.search(r"\bEND\s*;\s*$", upper):
                out.append("\n".join(buf))
                buf, in_trigger = [], False
        elif line.rstrip().endswith(";"):
            out.append("\n".join(buf))
            buf = []
    if buf and "".join(buf).strip():
        out.append("\n".join(buf))
    return out


def migrate(engine: Engine) -> int:
    files = sorted(MIGRATIONS_DIR.glob("[0-9][0-9][0-9][0-9]_*.sql"))
    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        version = cur.execute("PRAGMA user_version").fetchone()[0]
        for f in files:
            n = int(f.name[:4])
            if n <= version:
                continue
            # 一個檔案一個 transaction：sqlite3 預設讓 DDL 自動提交，所以明確 BEGIN，失敗時整檔回復
            cur.execute("BEGIN")
            try:
                for stmt in _split_sql(f.read_text(encoding="utf-8")):
                    cur.execute(stmt)
                cur.execute(f"PRAGMA user_version = {n}")
                raw.commit()
            except Exception:
                raw.rollback()
                raise
            version = n
        cur.close()
        return int(version)
    finally:
        raw.close()


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat(timespec="milliseconds") if dt else None


def parse_dt(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None
