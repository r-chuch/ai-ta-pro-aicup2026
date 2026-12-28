"""AuditService：驗證雜湊鏈、交叉核對 turns 與稽核事件、匯出紀錄。"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from ai_ta.audit.export import export_meta, to_html, to_jsonl, to_markdown
from ai_ta.audit.verify import VerifyReport, verify_events
from ai_ta.domain import Phase
from ai_ta.ports.audit import AuditEventType, AuditFilter, AuditLog
from ai_ta.ports.clock import Clock
from ai_ta.ports.repositories import ThreadRepository, TurnRepository

ExportFormat = Literal["jsonl", "md", "html"]


class ExportResult(BaseModel):
    filename: str
    path: str
    format: str
    content: str
    head_hash: str
    head_seq: int
    verify_ok: bool


class AuditService:
    def __init__(
        self,
        *,
        audit: AuditLog,
        threads: ThreadRepository,
        turns: TurnRepository,
        clock: Clock,
        env: str,
        exports_dir: Path,
    ) -> None:
        self.audit = audit
        self.threads = threads
        self.turns = turns
        self.clock = clock
        self.env = env
        self.exports_dir = exports_dir

    def verify(self, *, cross_check: bool = True) -> VerifyReport:
        report = verify_events(self.audit.iter_events())
        if cross_check:
            replies = {
                ev.turn_id: ev.payload.get("text")
                for ev in self.audit.iter_events(AuditFilter(types=[AuditEventType.ASSISTANT_REPLY.value]))
            }
            for t in self.turns.list_all():
                if t.id not in replies:
                    report.problems.append(f"turn {t.id[:8]}：稽核紀錄裡沒有對應的 assistant_reply 事件")
                elif replies[t.id] != t.assistant_text:
                    report.problems.append(f"turn {t.id[:8]}：turns 表的回覆與稽核紀錄不一致（turns 被修改）")
            report.ok = not report.problems
        return report

    def export(self, fmt: ExportFormat, *, phase: Phase | None = None) -> ExportResult:
        now = self.clock.now()
        suffix = f"_{phase.value}" if phase and fmt != "jsonl" else ""
        stem = f"ai_ta_{self.env}_{now.strftime('%Y%m%d_%H%M%S')}{suffix}"
        filename = f"{stem}.{fmt}"
        # 先記下匯出事件，再計算 head：匯出檔包含這筆事件本身
        self.audit.append(AuditEventType.EXPORT_CREATED, {"format": fmt, "phase": phase.value if phase else None,
                                                          "filename": filename})
        events = list(self.audit.iter_events())
        report = verify_events(events)
        meta = export_meta(env=self.env, exported_at=now, count=report.count, head_hash=report.head_hash,
                           head_seq=report.head_seq, filename=filename)
        if fmt == "jsonl":
            content = to_jsonl(events, meta)
        else:
            threads = self.threads.list_all()
            turns_by_thread = {t.id: self.turns.list_by_thread(t.id) for t in threads}
            md = to_markdown(threads=threads, turns_by_thread=turns_by_thread, meta=meta, phase=phase)
            content = md if fmt == "md" else to_html(md)
        self.exports_dir.mkdir(parents=True, exist_ok=True)
        path = self.exports_dir / filename
        path.write_text(content, encoding="utf-8")
        return ExportResult(filename=filename, path=str(path), format=fmt, content=content,
                            head_hash=report.head_hash, head_seq=report.head_seq, verify_ok=report.ok)
