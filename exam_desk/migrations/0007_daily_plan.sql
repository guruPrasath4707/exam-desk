-- One rating after practising a topic.
CREATE TABLE topic_check (
    id          INTEGER PRIMARY KEY,
    topic_id    TEXT NOT NULL REFERENCES topic (id),
    checked_on  TEXT NOT NULL,
    result      TEXT NOT NULL CHECK (result IN ('weak', 'shaky', 'solid')),
    minutes     INTEGER NOT NULL CHECK (minutes BETWEEN 0 AND 600)
);
CREATE INDEX topic_check_topic ON topic_check (topic_id);

-- The own day of a test in one course, and the units it covers. Set on the Tests page.
CREATE TABLE exam (
    course_id  TEXT NOT NULL REFERENCES course (id),
    window_id  TEXT NOT NULL REFERENCES test_window (id),
    held_on    TEXT,                   -- NULL means only the window is known
    PRIMARY KEY (course_id, window_id)
);
CREATE TABLE exam_unit (
    window_id  TEXT NOT NULL REFERENCES test_window (id),
    unit_id    TEXT NOT NULL REFERENCES unit (id),
    PRIMARY KEY (window_id, unit_id)
);

-- From the semester file. NULL means the file does not say.
ALTER TABLE test_window ADD COLUMN final INTEGER CHECK (final IN (0, 1));
