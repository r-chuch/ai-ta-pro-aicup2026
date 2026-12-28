-- AI TA 資料庫 schema v1
-- 只能新增的表（turns、audit_events、bench_runs、bench_replies、reflections）以 trigger 拒絕 UPDATE／DELETE。
-- sessions、question_threads 可以更新（封存、切換 Phase、狀態機），但不能刪除。

CREATE TABLE sessions (
    id            TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL,
    title         TEXT NOT NULL,
    current_phase TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    archived      INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE question_threads (
    id           TEXT PRIMARY KEY,
    session_id   TEXT NOT NULL REFERENCES sessions(id),
    phase        TEXT NOT NULL,
    title        TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('open', 'resolved', 'abandoned')),
    current_tier INTEGER NOT NULL CHECK (current_tier BETWEEN 1 AND 3),
    opened_at    TEXT NOT NULL,
    closed_at    TEXT
);
CREATE INDEX ix_threads_session ON question_threads(session_id);

CREATE TABLE turns (
    id                TEXT PRIMARY KEY,
    thread_id         TEXT NOT NULL REFERENCES question_threads(id),
    session_id        TEXT NOT NULL REFERENCES sessions(id),
    seq               INTEGER NOT NULL,
    kind              TEXT NOT NULL,
    phase             TEXT NOT NULL,
    tier              INTEGER NOT NULL,
    user_text         TEXT NOT NULL,
    user_thinking     TEXT NOT NULL,
    assistant_text    TEXT NOT NULL,
    check_passed      INTEGER NOT NULL,
    attempt_count     INTEGER NOT NULL,
    rewritten         INTEGER NOT NULL,
    gated             INTEGER NOT NULL,
    fallback_used     INTEGER NOT NULL,
    prompt_version    TEXT NOT NULL,
    model             TEXT NOT NULL,
    params_json       TEXT NOT NULL,
    retrieved_json    TEXT NOT NULL,
    attempts_json     TEXT NOT NULL,
    latency_ms        INTEGER NOT NULL,
    prompt_tokens     INTEGER,
    completion_tokens INTEGER,
    created_at        TEXT NOT NULL,
    UNIQUE (thread_id, seq)
);
CREATE INDEX ix_turns_thread ON turns(thread_id);
CREATE INDEX ix_turns_phase ON turns(phase);

CREATE TABLE audit_events (
    seq          INTEGER PRIMARY KEY,
    ts           TEXT NOT NULL,
    type         TEXT NOT NULL,
    session_id   TEXT,
    thread_id    TEXT,
    turn_id      TEXT,
    payload_json TEXT NOT NULL,
    prev_hash    TEXT NOT NULL,
    hash         TEXT NOT NULL UNIQUE
);
CREATE INDEX ix_audit_session ON audit_events(session_id);
CREATE INDEX ix_audit_thread ON audit_events(thread_id);
CREATE INDEX ix_audit_type ON audit_events(type);

CREATE TABLE reflections (
    id                   TEXT PRIMARY KEY,
    phase                TEXT NOT NULL,
    version              INTEGER NOT NULL,
    text                 TEXT NOT NULL,
    cjk_chars            INTEGER NOT NULL,
    en_words             INTEGER NOT NULL,
    linked_turn_ids_json TEXT NOT NULL,
    created_at           TEXT NOT NULL,
    UNIQUE (phase, version)
);

CREATE TABLE bench_questions (
    id              TEXT PRIMARY KEY,
    phase           TEXT NOT NULL,
    text            TEXT NOT NULL,
    text_hash       TEXT NOT NULL,
    thinking        TEXT NOT NULL,
    key_points_json TEXT NOT NULL
);

CREATE TABLE bench_runs (
    id                   TEXT PRIMARY KEY,
    label                TEXT NOT NULL,
    config_snapshot_json TEXT NOT NULL,
    created_at           TEXT NOT NULL
);

CREATE TABLE bench_replies (
    id                 TEXT PRIMARY KEY,
    run_id             TEXT REFERENCES bench_runs(id),
    question_id        TEXT NOT NULL REFERENCES bench_questions(id),
    question_text_hash TEXT NOT NULL,
    source             TEXT NOT NULL,
    model_label        TEXT NOT NULL,
    tier               INTEGER,
    text               TEXT NOT NULL,
    text_hash          TEXT NOT NULL,
    origin             TEXT NOT NULL,
    captured_at        TEXT NOT NULL,
    turn_id            TEXT,
    metrics_json       TEXT NOT NULL
);
CREATE INDEX ix_replies_question ON bench_replies(question_id);

CREATE TABLE bench_scores (
    id                 TEXT PRIMARY KEY,
    reply_id           TEXT NOT NULL REFERENCES bench_replies(id),
    dimension          TEXT NOT NULL,
    score              INTEGER NOT NULL CHECK (score BETWEEN 1 AND 5),
    evidence_quote     TEXT NOT NULL,
    evidence_turn_id   TEXT,
    note               TEXT NOT NULL,
    weakness_tags_json TEXT NOT NULL,
    updated_at         TEXT NOT NULL,
    UNIQUE (reply_id, dimension)
);

-- ---- 只能新增：拒絕 UPDATE／DELETE ----
CREATE TRIGGER turns_no_update BEFORE UPDATE ON turns
BEGIN SELECT RAISE(ABORT, 'turns is append-only'); END;
CREATE TRIGGER turns_no_delete BEFORE DELETE ON turns
BEGIN SELECT RAISE(ABORT, 'turns is append-only'); END;

CREATE TRIGGER audit_no_update BEFORE UPDATE ON audit_events
BEGIN SELECT RAISE(ABORT, 'audit_events is append-only'); END;
CREATE TRIGGER audit_no_delete BEFORE DELETE ON audit_events
BEGIN SELECT RAISE(ABORT, 'audit_events is append-only'); END;

CREATE TRIGGER reflections_no_update BEFORE UPDATE ON reflections
BEGIN SELECT RAISE(ABORT, 'reflections is append-only (save a new version)'); END;
CREATE TRIGGER reflections_no_delete BEFORE DELETE ON reflections
BEGIN SELECT RAISE(ABORT, 'reflections is append-only'); END;

CREATE TRIGGER bench_runs_no_update BEFORE UPDATE ON bench_runs
BEGIN SELECT RAISE(ABORT, 'bench_runs is append-only'); END;
CREATE TRIGGER bench_runs_no_delete BEFORE DELETE ON bench_runs
BEGIN SELECT RAISE(ABORT, 'bench_runs is append-only'); END;

CREATE TRIGGER bench_replies_no_update BEFORE UPDATE ON bench_replies
BEGIN SELECT RAISE(ABORT, 'bench_replies is append-only'); END;
CREATE TRIGGER bench_replies_no_delete BEFORE DELETE ON bench_replies
BEGIN SELECT RAISE(ABORT, 'bench_replies is append-only'); END;

-- 工作階段與問題串：只能封存或結束，不能刪除
CREATE TRIGGER sessions_no_delete BEFORE DELETE ON sessions
BEGIN SELECT RAISE(ABORT, 'sessions cannot be deleted (archive instead)'); END;
CREATE TRIGGER threads_no_delete BEFORE DELETE ON question_threads
BEGIN SELECT RAISE(ABORT, 'question_threads cannot be deleted'); END;
-- 結束的問題串不能再改回 open，也不能改 session／原始問題
CREATE TRIGGER threads_closed_immutable BEFORE UPDATE ON question_threads
WHEN OLD.status <> 'open'
BEGIN SELECT RAISE(ABORT, 'closed thread is immutable'); END;
CREATE TRIGGER threads_identity_immutable BEFORE UPDATE OF session_id, title, opened_at, phase ON question_threads
BEGIN SELECT RAISE(ABORT, 'thread identity is immutable'); END;
