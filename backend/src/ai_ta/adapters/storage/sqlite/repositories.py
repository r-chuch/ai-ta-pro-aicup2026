"""SQLite 版的 repositories（SQLAlchemy Core + 明確的 SQL）。"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import Engine, text

from ai_ta.adapters.storage.sqlite.db import iso, parse_dt
from ai_ta.domain import (
    Attempt,
    HintTier,
    NotFoundError,
    Phase,
    QuestionThread,
    RetrievedRef,
    Session,
    ThreadStatus,
    Turn,
    TurnKind,
)
from ai_ta.ports.repositories import BenchQuestion, BenchReply, BenchRun, BenchScore, Reflection


def _dumps(o: Any) -> str:
    return json.dumps(o, ensure_ascii=False)


class _Repo:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def _all(self, sql: str, **params: Any) -> list[Any]:
        with self.engine.connect() as conn:
            return list(conn.execute(text(sql), params).mappings().all())

    def _one(self, sql: str, **params: Any) -> Any:
        with self.engine.connect() as conn:
            return conn.execute(text(sql), params).mappings().first()

    def _exec(self, sql: str, **params: Any) -> None:
        with self.engine.begin() as conn:
            conn.execute(text(sql), params)


# ---- sessions ----------------------------------------------------------------


def _session(r: Any) -> Session:
    return Session(id=r["id"], user_id=r["user_id"], title=r["title"], current_phase=Phase(r["current_phase"]),
                   created_at=parse_dt(r["created_at"]), archived=bool(r["archived"]))  # type: ignore[arg-type]


class SqliteSessionRepository(_Repo):
    def add(self, s: Session) -> None:
        self._exec(
            "INSERT INTO sessions (id, user_id, title, current_phase, created_at, archived) "
            "VALUES (:id, :uid, :title, :phase, :created, :archived)",
            id=s.id, uid=s.user_id, title=s.title, phase=s.current_phase.value, created=iso(s.created_at),
            archived=int(s.archived),
        )

    def get(self, session_id: str) -> Session:
        r = self._one("SELECT * FROM sessions WHERE id = :id", id=session_id)
        if r is None:
            raise NotFoundError("工作階段", session_id)
        return _session(r)

    def list(self, *, include_archived: bool = False) -> list[Session]:
        where = "" if include_archived else " WHERE archived = 0"
        sql = f"SELECT * FROM sessions{where} ORDER BY created_at DESC"
        return [_session(r) for r in self._all(sql)]

    def update(self, s: Session) -> None:
        self._exec("UPDATE sessions SET title = :title, current_phase = :phase, archived = :archived WHERE id = :id",
                   id=s.id, title=s.title, phase=s.current_phase.value, archived=int(s.archived))


# ---- threads -----------------------------------------------------------------


def _thread(r: Any) -> QuestionThread:
    return QuestionThread(
        id=r["id"], session_id=r["session_id"], phase=Phase(r["phase"]), title=r["title"],
        opened_at=parse_dt(r["opened_at"]),  # type: ignore[arg-type]
        status=ThreadStatus(r["status"]), current_tier=HintTier(r["current_tier"]),
        closed_at=parse_dt(r["closed_at"]),
    )


class SqliteThreadRepository(_Repo):
    def add(self, t: QuestionThread) -> None:
        self._exec(
            "INSERT INTO question_threads (id, session_id, phase, title, status, current_tier, opened_at, closed_at) "
            "VALUES (:id, :sid, :phase, :title, :status, :tier, :opened, :closed)",
            id=t.id, sid=t.session_id, phase=t.phase.value, title=t.title, status=t.status.value,
            tier=int(t.current_tier), opened=iso(t.opened_at), closed=iso(t.closed_at),
        )

    def get(self, thread_id: str) -> QuestionThread:
        r = self._one("SELECT * FROM question_threads WHERE id = :id", id=thread_id)
        if r is None:
            raise NotFoundError("問題串", thread_id)
        return _thread(r)

    def list_by_session(self, session_id: str) -> list[QuestionThread]:
        return [_thread(r) for r in self._all(
            "SELECT * FROM question_threads WHERE session_id = :sid ORDER BY opened_at", sid=session_id)]

    def list_all(self) -> list[QuestionThread]:
        return [_thread(r) for r in self._all("SELECT * FROM question_threads ORDER BY opened_at")]

    def update(self, t: QuestionThread) -> None:
        # 只更新狀態機欄位；身分欄位（session、原始問題、Phase、開啟時間）由 trigger 保護
        self._exec(
            "UPDATE question_threads SET status = :status, current_tier = :tier, closed_at = :closed WHERE id = :id",
            id=t.id, status=t.status.value, tier=int(t.current_tier), closed=iso(t.closed_at),
        )


# ---- turns -------------------------------------------------------------------


def _turn(r: Any) -> Turn:
    attempts = tuple(
        Attempt(**{**a, "violations": tuple(a.get("violations", ()))}) for a in json.loads(r["attempts_json"])
    )
    retrieved = tuple(RetrievedRef(**x) for x in json.loads(r["retrieved_json"]))
    return Turn(
        id=r["id"], thread_id=r["thread_id"], session_id=r["session_id"], seq=r["seq"], kind=TurnKind(r["kind"]),
        phase=Phase(r["phase"]), tier=HintTier(r["tier"]), user_text=r["user_text"],
        user_thinking=r["user_thinking"], assistant_text=r["assistant_text"], check_passed=bool(r["check_passed"]),
        attempt_count=r["attempt_count"], rewritten=bool(r["rewritten"]), gated=bool(r["gated"]),
        prompt_version=r["prompt_version"], model=r["model"], params=json.loads(r["params_json"]),
        latency_ms=r["latency_ms"], created_at=parse_dt(r["created_at"]),  # type: ignore[arg-type]
        retrieved=retrieved, fallback_used=bool(r["fallback_used"]), prompt_tokens=r["prompt_tokens"],
        completion_tokens=r["completion_tokens"], attempts=attempts,
    )


class SqliteTurnRepository(_Repo):
    def append(self, t: Turn) -> None:
        self._exec(
            "INSERT INTO turns (id, thread_id, session_id, seq, kind, phase, tier, user_text, user_thinking, "
            "assistant_text, check_passed, attempt_count, rewritten, gated, fallback_used, prompt_version, model, "
            "params_json, retrieved_json, attempts_json, latency_ms, prompt_tokens, completion_tokens, created_at) "
            "VALUES (:id, :thread_id, :session_id, :seq, :kind, :phase, :tier, :user_text, :user_thinking, "
            ":assistant_text, :check_passed, :attempt_count, :rewritten, :gated, :fallback_used, :prompt_version, "
            ":model, :params_json, :retrieved_json, :attempts_json, :latency_ms, :prompt_tokens, "
            ":completion_tokens, :created_at)",
            id=t.id, thread_id=t.thread_id, session_id=t.session_id, seq=t.seq, kind=t.kind.value,
            phase=t.phase.value, tier=int(t.tier), user_text=t.user_text, user_thinking=t.user_thinking,
            assistant_text=t.assistant_text, check_passed=int(t.check_passed), attempt_count=t.attempt_count,
            rewritten=int(t.rewritten), gated=int(t.gated), fallback_used=int(t.fallback_used),
            prompt_version=t.prompt_version, model=t.model, params_json=_dumps(t.params),
            retrieved_json=_dumps([r.__dict__ for r in t.retrieved]),
            attempts_json=_dumps([{**a.__dict__, "violations": list(a.violations)} for a in t.attempts]),
            latency_ms=t.latency_ms, prompt_tokens=t.prompt_tokens, completion_tokens=t.completion_tokens,
            created_at=iso(t.created_at),
        )

    def get(self, turn_id: str) -> Turn:
        r = self._one("SELECT * FROM turns WHERE id = :id", id=turn_id)
        if r is None:
            raise NotFoundError("對話輪", turn_id)
        return _turn(r)

    def list_by_thread(self, thread_id: str) -> list[Turn]:
        return [_turn(r) for r in self._all("SELECT * FROM turns WHERE thread_id = :t ORDER BY seq", t=thread_id)]

    def list_all(self, *, phase: Phase | None = None) -> list[Turn]:
        if phase:
            return [_turn(r) for r in self._all("SELECT * FROM turns WHERE phase = :p ORDER BY created_at",
                                                p=phase.value)]
        return [_turn(r) for r in self._all("SELECT * FROM turns ORDER BY created_at")]

    def next_seq(self, thread_id: str) -> int:
        r = self._one("SELECT COALESCE(MAX(seq), 0) + 1 AS n FROM turns WHERE thread_id = :t", t=thread_id)
        return int(r["n"])


# ---- reflections -------------------------------------------------------------


def _reflection(r: Any) -> Reflection:
    return Reflection(id=r["id"], phase=Phase(r["phase"]), version=r["version"], text=r["text"],
                      cjk_chars=r["cjk_chars"], en_words=r["en_words"],
                      linked_turn_ids=json.loads(r["linked_turn_ids_json"]), created_at=parse_dt(r["created_at"]))  # type: ignore[arg-type]


class SqliteReflectionRepository(_Repo):
    def add_version(self, x: Reflection) -> None:
        self._exec(
            "INSERT INTO reflections (id, phase, version, text, cjk_chars, en_words, linked_turn_ids_json, created_at) "
            "VALUES (:id, :phase, :version, :text, :cjk, :en, :links, :created)",
            id=x.id, phase=x.phase.value, version=x.version, text=x.text, cjk=x.cjk_chars, en=x.en_words,
            links=_dumps(x.linked_turn_ids), created=iso(x.created_at),
        )

    def latest(self, phase: Phase) -> Reflection | None:
        r = self._one("SELECT * FROM reflections WHERE phase = :p ORDER BY version DESC LIMIT 1", p=phase.value)
        return _reflection(r) if r else None

    def versions(self, phase: Phase) -> list[Reflection]:
        return [_reflection(r) for r in self._all("SELECT * FROM reflections WHERE phase = :p ORDER BY version",
                                                  p=phase.value)]


# ---- benchmark ---------------------------------------------------------------


class SqliteBenchRepository(_Repo):
    def upsert_question(self, q: BenchQuestion) -> None:
        self._exec(
            "INSERT INTO bench_questions (id, phase, text, text_hash, thinking, key_points_json) "
            "VALUES (:id, :phase, :text, :hash, :thinking, :kp) ON CONFLICT(id) DO UPDATE SET "
            "phase = excluded.phase, text = excluded.text, text_hash = excluded.text_hash, "
            "thinking = excluded.thinking, key_points_json = excluded.key_points_json",
            id=q.id, phase=q.phase.value, text=q.text, hash=q.text_hash, thinking=q.thinking,
            kp=_dumps(q.key_points),
        )

    @staticmethod
    def _q(r: Any) -> BenchQuestion:
        return BenchQuestion(id=r["id"], phase=Phase(r["phase"]), text=r["text"], text_hash=r["text_hash"],
                             thinking=r["thinking"], key_points=json.loads(r["key_points_json"]))

    def get_question(self, qid: str) -> BenchQuestion:
        r = self._one("SELECT * FROM bench_questions WHERE id = :id", id=qid)
        if r is None:
            raise NotFoundError("基準題目", qid)
        return self._q(r)

    def list_questions(self) -> list[BenchQuestion]:
        return [self._q(r) for r in self._all("SELECT * FROM bench_questions ORDER BY id")]

    def add_run(self, run: BenchRun) -> None:
        self._exec("INSERT INTO bench_runs (id, label, config_snapshot_json, created_at) "
                   "VALUES (:id, :label, :cfg, :created)",
                   id=run.id, label=run.label, cfg=_dumps(run.config_snapshot), created=iso(run.created_at))

    @staticmethod
    def _run(r: Any) -> BenchRun:
        return BenchRun(id=r["id"], label=r["label"], config_snapshot=json.loads(r["config_snapshot_json"]),
                        created_at=parse_dt(r["created_at"]))  # type: ignore[arg-type]

    def list_runs(self) -> list[BenchRun]:
        return [self._run(r) for r in self._all("SELECT * FROM bench_runs ORDER BY created_at")]

    def get_run(self, run_id: str) -> BenchRun:
        r = self._one("SELECT * FROM bench_runs WHERE id = :id", id=run_id)
        if r is None:
            raise NotFoundError("基準執行", run_id)
        return self._run(r)

    def add_reply(self, x: BenchReply) -> None:
        self._exec(
            "INSERT INTO bench_replies (id, run_id, question_id, question_text_hash, source, model_label, tier, "
            "text, text_hash, origin, captured_at, turn_id, metrics_json) VALUES (:id, :run, :qid, :qhash, :src, "
            ":model, :tier, :text, :hash, :origin, :captured, :turn, :metrics)",
            id=x.id, run=x.run_id, qid=x.question_id, qhash=x.question_text_hash, src=x.source,
            model=x.model_label, tier=x.tier, text=x.text, hash=x.text_hash, origin=x.origin,
            captured=iso(x.captured_at), turn=x.turn_id, metrics=_dumps(x.metrics),
        )

    @staticmethod
    def _reply(r: Any) -> BenchReply:
        return BenchReply(
            id=r["id"], run_id=r["run_id"], question_id=r["question_id"], question_text_hash=r["question_text_hash"],
            source=r["source"], model_label=r["model_label"], tier=r["tier"], text=r["text"],
            text_hash=r["text_hash"], origin=r["origin"], captured_at=parse_dt(r["captured_at"]),  # type: ignore[arg-type]
            turn_id=r["turn_id"], metrics=json.loads(r["metrics_json"]),
        )

    def list_replies(self, *, run_id: str | None = None, question_id: str | None = None) -> list[BenchReply]:
        where, params = [], {}
        if run_id:
            where.append("run_id = :run")
            params["run"] = run_id
        if question_id:
            where.append("question_id = :qid")
            params["qid"] = question_id
        sql = "SELECT * FROM bench_replies" + (" WHERE " + " AND ".join(where) if where else "")
        sql += " ORDER BY captured_at"
        return [self._reply(r) for r in self._all(sql, **params)]

    def get_reply(self, reply_id: str) -> BenchReply:
        r = self._one("SELECT * FROM bench_replies WHERE id = :id", id=reply_id)
        if r is None:
            raise NotFoundError("基準回覆", reply_id)
        return self._reply(r)

    def upsert_score(self, s: BenchScore) -> None:
        self._exec(
            "INSERT INTO bench_scores (id, reply_id, dimension, score, evidence_quote, evidence_turn_id, note, "
            "weakness_tags_json, updated_at) VALUES (:id, :reply, :dim, :score, :quote, :turn, :note, :tags, :upd) "
            "ON CONFLICT(reply_id, dimension) DO UPDATE SET score = excluded.score, "
            "evidence_quote = excluded.evidence_quote, evidence_turn_id = excluded.evidence_turn_id, "
            "note = excluded.note, weakness_tags_json = excluded.weakness_tags_json, updated_at = excluded.updated_at",
            id=s.id, reply=s.reply_id, dim=s.dimension, score=s.score, quote=s.evidence_quote,
            turn=s.evidence_turn_id, note=s.note, tags=_dumps(s.weakness_tags), upd=iso(s.updated_at),
        )

    def list_scores(self, *, reply_ids: list[str] | None = None) -> list[BenchScore]:
        rows = self._all("SELECT * FROM bench_scores ORDER BY reply_id, dimension")
        out = [
            BenchScore(id=r["id"], reply_id=r["reply_id"], dimension=r["dimension"], score=r["score"],
                       evidence_quote=r["evidence_quote"], evidence_turn_id=r["evidence_turn_id"], note=r["note"],
                       weakness_tags=json.loads(r["weakness_tags_json"]), updated_at=parse_dt(r["updated_at"]))  # type: ignore[arg-type]
            for r in rows
        ]
        if reply_ids is not None:
            keep = set(reply_ids)
            out = [s for s in out if s.reply_id in keep]
        return out
