-- One try at one question. Without submitted_at the answer stays closed.
CREATE TABLE attempt (
    id            INTEGER PRIMARY KEY,
    question_id   INTEGER NOT NULL REFERENCES question (id) ON DELETE CASCADE,
    sitting_id    INTEGER REFERENCES sitting (id) ON DELETE CASCADE,  -- NULL: tried on its own
    started_on    TEXT NOT NULL,
    started_at    TEXT NOT NULL,
    submitted_at  TEXT,
    written       TEXT NOT NULL DEFAULT '',
    result        TEXT CHECK (result IN ('full', 'partial', 'failed')),  -- NULL: not finished
    reason        TEXT CHECK (reason IN ('not known', 'forgot a step', 'careless slip', 'out of time', 'misread')),
    minutes       INTEGER CHECK (minutes BETWEEN 0 AND 600),
    -- The rating it gave its topic. Taking the rating back removes the attempt too.
    check_id      INTEGER REFERENCES topic_check (id) ON DELETE CASCADE
);
CREATE INDEX attempt_question ON attempt (question_id);
CREATE INDEX attempt_sitting ON attempt (sitting_id);
CREATE INDEX attempt_check ON attempt (check_id);

-- The key points that were there.
CREATE TABLE attempt_point (
    attempt_id    INTEGER NOT NULL REFERENCES attempt (id) ON DELETE CASCADE,
    key_point_id  INTEGER NOT NULL REFERENCES key_point (id) ON DELETE CASCADE,
    PRIMARY KEY (attempt_id, key_point_id)
);
