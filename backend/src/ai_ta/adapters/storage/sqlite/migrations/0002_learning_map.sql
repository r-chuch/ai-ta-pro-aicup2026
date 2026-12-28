-- AI TA 資料庫 schema v2：學生判讀與學習地圖。不更動 v1 的資料表。
-- turn_signals 只能新增；learning_notes 可以修改與隱藏，不能刪除（每次變更另外寫入 audit_events）。

CREATE TABLE thread_states (
    thread_id      TEXT PRIMARY KEY REFERENCES question_threads(id),
    topic_id       TEXT,
    kind           TEXT NOT NULL DEFAULT 'guide' CHECK (kind IN ('guide', 'fact', 'utility')),
    stuck_streak   INTEGER NOT NULL DEFAULT 0,
    has_new_effort INTEGER NOT NULL DEFAULT 0,
    needs_help     INTEGER NOT NULL DEFAULT 0,
    resumed_from   TEXT REFERENCES question_threads(id),
    corrected      INTEGER NOT NULL DEFAULT 0,
    updated_at     TEXT NOT NULL
);
CREATE INDEX ix_thread_states_topic ON thread_states(topic_id);

CREATE TABLE turn_signals (
    turn_id          TEXT PRIMARY KEY REFERENCES turns(id),
    thread_id        TEXT NOT NULL REFERENCES question_threads(id),
    intent           TEXT NOT NULL,
    relation         TEXT NOT NULL,
    topic_id         TEXT,
    stuck            INTEGER NOT NULL,
    effort           TEXT NOT NULL,
    effort_quote     TEXT NOT NULL,
    tier_before      INTEGER NOT NULL,
    tier_after       INTEGER NOT NULL,
    rule             TEXT NOT NULL,
    reason           TEXT NOT NULL,
    approach         TEXT NOT NULL,
    technique        TEXT NOT NULL,
    skill            TEXT NOT NULL,
    tools_json       TEXT NOT NULL,
    corrects_turn_id TEXT REFERENCES turns(id),
    detail_json      TEXT NOT NULL,
    created_at       TEXT NOT NULL
);
CREATE INDEX ix_turn_signals_thread ON turn_signals(thread_id);

CREATE TABLE learning_notes (
    id         TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL,
    topic_id   TEXT NOT NULL,
    type       TEXT NOT NULL CHECK (type IN ('question', 'idea', 'attempt', 'hint', 'reflection')),
    text       TEXT NOT NULL,
    source     TEXT NOT NULL CHECK (source IN ('auto', 'student')),
    tier       INTEGER,
    session_id TEXT REFERENCES sessions(id),
    thread_id  TEXT REFERENCES question_threads(id),
    turn_id    TEXT REFERENCES turns(id),
    x          REAL,
    y          REAL,
    hidden     INTEGER NOT NULL DEFAULT 0,
    edited     INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX ix_notes_topic ON learning_notes(user_id, topic_id);
CREATE INDEX ix_notes_thread ON learning_notes(thread_id);

CREATE TABLE note_links (
    from_id TEXT NOT NULL REFERENCES learning_notes(id),
    to_id   TEXT NOT NULL REFERENCES learning_notes(id),
    type    TEXT NOT NULL CHECK (type IN ('next', 'related')),
    PRIMARY KEY (from_id, to_id, type)
);

CREATE TRIGGER turn_signals_no_update BEFORE UPDATE ON turn_signals
BEGIN SELECT RAISE(ABORT, 'turn_signals is append-only'); END;
CREATE TRIGGER turn_signals_no_delete BEFORE DELETE ON turn_signals
BEGIN SELECT RAISE(ABORT, 'turn_signals is append-only'); END;
CREATE TRIGGER notes_no_delete BEFORE DELETE ON learning_notes
BEGIN SELECT RAISE(ABORT, 'learning_notes cannot be deleted (hide instead)'); END;
