"""BenchService：題目集、TA 自動跑完三層、外部回覆匯入、四面向評分、比較報告。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from ai_ta.benchmark.metrics import reply_metrics
from ai_ta.benchmark.question_set import DIMENSIONS, coverage_by_phase, load_questions, question_hash
from ai_ta.benchmark.report import build_report
from ai_ta.domain import Phase, TurnKind, new_id
from ai_ta.domain.errors import ValidationError as InputError
from ai_ta.ports.audit import AuditEventType, AuditLog
from ai_ta.ports.clock import Clock
from ai_ta.ports.repositories import (
    BenchReply,
    BenchRepository,
    BenchRun,
    BenchScore,
    ReplyOrigin,
    ReplySource,
    TurnRepository,
)
from ai_ta.services.chat import ChatService

BENCH_SESSION_TITLE = "基準測試：{label}"


def _norm_ws(s: str) -> str:
    return " ".join(s.split())


class BenchService:
    def __init__(
        self,
        *,
        repo: BenchRepository,
        chat: ChatService,
        turns: TurnRepository,
        audit: AuditLog,
        clock: Clock,
        questions_file: Path,
        config_snapshot: Any,  # Callable[[], dict]
        out_dir: Path,
    ) -> None:
        self.repo = repo
        self.chat = chat
        self.turns = turns
        self.audit = audit
        self.clock = clock
        self.questions_file = questions_file
        self._snapshot = config_snapshot
        self.out_dir = out_dir

    # ---- 題目 ----

    def sync_questions(self) -> dict[str, Any]:
        """從 questions.yaml 匯入或更新題目。改了問法會產生新的 hash，舊回覆在報告中標成失效。"""
        if not self.questions_file.exists():
            return {"synced": 0, "changed": [], "coverage": {}}
        existing = {q.id: q for q in self.repo.list_questions()}
        changed = []
        qs = load_questions(self.questions_file)
        for q in qs:
            old = existing.get(q.id)
            if old and old.text_hash != q.text_hash:
                changed.append(q.id)
            self.repo.upsert_question(q)
        return {"synced": len(qs), "changed": changed, "coverage": coverage_by_phase(qs)}

    def questions(self) -> list[dict[str, Any]]:
        replies = self.repo.list_replies()
        scores = self.repo.list_scores()
        scored = {(s.reply_id, s.dimension) for s in scores}
        out = []
        for q in self.repo.list_questions():
            rs = [r for r in replies if r.question_id == q.id]
            out.append({
                **q.model_dump(),
                "replies": {src: sum(1 for r in rs if r.source == src) for src in ("ai_ta", "gpt", "claude", "other")},
                "scored": sum(1 for r in rs for d in DIMENSIONS if (r.id, d) in scored),
                "stale_replies": sum(1 for r in rs if r.question_text_hash != q.text_hash),
            })
        return out

    # ---- 執行 ----

    def create_run(self, label: str = "") -> BenchRun:
        run = BenchRun(id=new_id(), label=label.strip(), config_snapshot=self._snapshot(), created_at=self.clock.now())
        self.repo.add_run(run)
        return run

    async def run_ta(self, run_id: str, question_ids: list[str] | None = None) -> list[BenchReply]:
        """TA 端：每題開新問題串取得 Tier 1，再模擬「更多提示」兩次取得 Tier 2、Tier 3，三層回覆都保存。"""
        run = self.repo.get_run(run_id)
        qs = [q for q in self.repo.list_questions() if not question_ids or q.id in question_ids]
        if not qs:
            raise InputError("沒有可執行的題目，請先同步題目集（questions.yaml）")
        session = self.chat.create_session(title=BENCH_SESSION_TITLE.format(label=run.label or run.id[:8]),
                                           phase=qs[0].phase)
        out: list[BenchReply] = []
        for q in qs:
            thread = self.chat.open_thread(session.id, question=q.text, phase=q.phase)
            plan = [(TurnKind.ASK, q.text, q.thinking or "（基準測試：沒有附想法）"),
                    (TurnKind.MORE_HINTS, "", ""), (TurnKind.MORE_HINTS, "", "")]
            for kind, text, thinking in plan:
                req, sess, th = self.chat.prepare(thread.id, kind, text=text, thinking=thinking, phase=q.phase)
                ctx = await self.chat.run(req, sess, th)
                assert ctx.turn is not None
                t = ctx.turn
                reply = BenchReply(
                    id=new_id(), run_id=run.id, question_id=q.id, question_text_hash=q.text_hash, source="ai_ta",
                    model_label=t.model, tier=int(t.tier), text=t.assistant_text,
                    text_hash=hashlib.sha256(t.assistant_text.encode()).hexdigest(), origin="auto",
                    captured_at=t.created_at, turn_id=t.id,
                    metrics={**reply_metrics(t.assistant_text, q.key_points), "latency_ms": t.latency_ms,
                             "attempts": t.attempt_count, "rewritten": t.rewritten, "fallback": t.fallback_used},
                )
                self.repo.add_reply(reply)
                self.audit.append(AuditEventType.BENCH_REPLY_ADDED, {
                    "run_id": run.id, "question_id": q.id, "source": "ai_ta", "tier": reply.tier,
                    "turn_id": t.id, "text_hash": reply.text_hash}, session_id=session.id, thread_id=thread.id)
                out.append(reply)
            self.chat.close_thread(thread.id, resolved=False, note="基準測試自動結束")
        return out

    def add_external(
        self,
        *,
        question_id: str,
        source: ReplySource,
        model_label: str,
        text: str,
        question_text_used: str,
        origin: ReplyOrigin = "paste",
        run_id: str | None = None,
    ) -> BenchReply:
        """GPT／Claude 端：使用者在官方介面提問後貼回或匯入。問法必須與題目一字不差（以雜湊比對）。"""
        q = self.repo.get_question(question_id)
        if not text.strip():
            raise InputError("回覆內容是空的")
        if not model_label.strip():
            raise InputError("請填外部模型名稱與版本（例如 GPT-5.2、Claude Opus 5.5），版本會隨時間變動")
        used_hash = question_hash(question_text_used)
        if used_hash != q.text_hash:
            raise InputError("外部端使用的問法與題目不一致。請用「複製原文」按鈕複製題目，兩邊必須一字不差")
        reply = BenchReply(
            id=new_id(), run_id=run_id, question_id=q.id, question_text_hash=used_hash, source=source,
            model_label=model_label.strip(), tier=None, text=text.strip(),
            text_hash=hashlib.sha256(text.strip().encode()).hexdigest(), origin=origin,
            captured_at=self.clock.now(), metrics=reply_metrics(text, q.key_points),
        )
        self.repo.add_reply(reply)
        self.audit.append(AuditEventType.BENCH_REPLY_ADDED, {
            "question_id": q.id, "source": source, "model_label": reply.model_label, "origin": origin,
            "text_hash": reply.text_hash, "text": reply.text})
        return reply

    def import_file(self, path: Path) -> list[BenchReply]:
        """匯入格式：JSON 陣列，每筆 {question_id, source, model_label, question_text, reply_text}。"""
        data = json.loads(path.read_text(encoding="utf-8"))
        return [
            self.add_external(question_id=d["question_id"], source=d["source"], model_label=d["model_label"],
                              text=d["reply_text"], question_text_used=d["question_text"], origin="import")
            for d in data
        ]

    # ---- 評分 ----

    def score(
        self,
        *,
        reply_id: str,
        dimension: str,
        score: int,
        evidence_quote: str,
        evidence_turn_id: str | None = None,
        note: str = "",
        weakness_tags: list[str] | None = None,
    ) -> BenchScore:
        if dimension not in DIMENSIONS:
            raise InputError(f"未知的評分面向：{dimension}（可用：{', '.join(DIMENSIONS)}）")
        if not 1 <= score <= 5:
            raise InputError("分數必須是 1–5")
        reply = self.repo.get_reply(reply_id)
        quote = evidence_quote.strip()
        if not quote:
            raise InputError("每個分數都要附引文（在回覆上選取文字）")
        source_text = reply.text
        if evidence_turn_id:
            turn = self.turns.get(evidence_turn_id)
            source_text = "\n".join([turn.assistant_text, turn.user_text, turn.user_thinking or ""])
        if _norm_ws(quote) not in _norm_ws(source_text) and _norm_ws(quote) not in _norm_ws(reply.text):
            raise InputError("引文必須是回覆或對話紀錄中的原文")
        s = BenchScore(id=new_id(), reply_id=reply_id, dimension=dimension, score=score, evidence_quote=quote,
                       evidence_turn_id=evidence_turn_id or reply.turn_id, note=note.strip(),
                       weakness_tags=[t.strip() for t in weakness_tags or [] if t.strip()],
                       updated_at=self.clock.now())
        self.repo.upsert_score(s)
        self.audit.append(AuditEventType.BENCH_SCORE_SAVED, {
            "reply_id": reply_id, "dimension": dimension, "score": score, "evidence_quote": quote,
            "weakness_tags": s.weakness_tags})
        return s

    # ---- 報告 ----

    def report(self, *, run_id: str | None = None, write: bool = True) -> tuple[str, Path | None]:
        replies = self.repo.list_replies()
        if run_id:
            replies = [r for r in replies if r.run_id in (run_id, None)]
        md = build_report(
            questions=self.repo.list_questions(),
            replies=replies,
            scores=self.repo.list_scores(reply_ids=[r.id for r in replies]),
            runs=[r for r in self.repo.list_runs() if not run_id or r.id == run_id],
            generated_at=self.clock.now().strftime("%Y-%m-%d %H:%M"),
        )
        path = None
        if write:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            path = self.out_dir / f"bench_report_{self.clock.now().strftime('%Y%m%d_%H%M%S')}.md"
            path.write_text(md, encoding="utf-8")
        return md, path

    def phases_covered(self) -> dict[str, int]:
        return {ph.value: sum(1 for q in self.repo.list_questions() if q.phase is ph) for ph in Phase}
