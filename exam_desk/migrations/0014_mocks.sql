-- A pattern is copied from a real paper by the owner: parts, questions, choices, marks, minutes.
CREATE TABLE pattern (
    id       INTEGER PRIMARY KEY,
    name     TEXT NOT NULL,
    minutes  INTEGER NOT NULL CHECK (minutes BETWEEN 5 AND 300),
    source   TEXT NOT NULL              -- the real paper it was read from
);
CREATE TABLE pattern_part (
    id          INTEGER PRIMARY KEY,
    pattern_id  INTEGER NOT NULL REFERENCES pattern (id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    name        TEXT NOT NULL,
    asked       INTEGER NOT NULL CHECK (asked BETWEEN 1 AND 60),
    counted     INTEGER NOT NULL CHECK (counted BETWEEN 1 AND asked),  -- how many you answer
    marks       INTEGER NOT NULL CHECK (marks BETWEEN 1 AND 100)
);

-- A mock keeps its own copy of everything, so a deleted pattern changes nothing.
CREATE TABLE mock (
    id          INTEGER PRIMARY KEY,
    course_id   TEXT NOT NULL REFERENCES course (id),
    name        TEXT NOT NULL,
    source      TEXT NOT NULL,
    maximum     INTEGER NOT NULL,
    target      INTEGER,                -- for the best grade still possible, when it started
    started_on  TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    ends_at     TEXT NOT NULL,
    ended_at    TEXT,                   -- handed in
    marked_at   TEXT,
    form_id     TEXT UNIQUE
);
CREATE TABLE mock_question (
    id           INTEGER PRIMARY KEY,
    mock_id      INTEGER NOT NULL REFERENCES mock (id) ON DELETE CASCADE,
    question_id  INTEGER REFERENCES question (id) ON DELETE SET NULL,
    attempt_id   INTEGER REFERENCES attempt (id) ON DELETE SET NULL,
    position     INTEGER NOT NULL,
    part         TEXT NOT NULL,
    counted      INTEGER NOT NULL,      -- how many questions of this part count
    marks        INTEGER NOT NULL,
    topic        TEXT,                  -- its title, for the result
    score        TEXT,                  -- NULL: not answered
    reason       TEXT
);
CREATE INDEX mock_question_mock ON mock_question (mock_id);

ALTER TABLE attempt ADD COLUMN mock_id INTEGER REFERENCES mock (id) ON DELETE CASCADE;
