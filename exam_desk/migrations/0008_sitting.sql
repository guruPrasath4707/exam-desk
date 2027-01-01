-- One sitting on a topic: read, close, recall, compare. A time that is empty means
-- that step was not reached. (0006 is kept free for the question bank.)
CREATE TABLE sitting (
    id           INTEGER PRIMARY KEY,
    topic_id     TEXT NOT NULL REFERENCES topic (id),
    started_on   TEXT NOT NULL,        -- the day, like the plan counts it
    started_at   TEXT NOT NULL,        -- day and time, for the minutes
    closed_at    TEXT,                 -- notes closed, recalling
    compared_at  TEXT,                 -- notes open again
    recalled     TEXT NOT NULL DEFAULT '',
    -- Filled when it is finished. Taking the rating back removes the sitting too.
    check_id     INTEGER REFERENCES topic_check (id) ON DELETE CASCADE
);
CREATE INDEX sitting_topic ON sitting (topic_id);

-- The points that were not recalled. They are shown first the next time.
CREATE TABLE missed_point (
    sitting_id  INTEGER NOT NULL REFERENCES sitting (id) ON DELETE CASCADE,
    point_id    INTEGER NOT NULL REFERENCES note_point (id) ON DELETE CASCADE,
    PRIMARY KEY (sitting_id, point_id)
);
