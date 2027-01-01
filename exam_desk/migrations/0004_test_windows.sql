-- When tests and exams are held, for the countdown. From the semester file.
CREATE TABLE test_window (
    id           TEXT PRIMARY KEY,
    semester_id  TEXT NOT NULL REFERENCES semester (id),
    name         TEXT NOT NULL,
    starts_on    TEXT NOT NULL,
    ends_on      TEXT,                 -- NULL means the last day is not known
    source       TEXT,
    confirmed    INTEGER NOT NULL DEFAULT 0 CHECK (confirmed IN (0, 1))
);
CREATE INDEX test_window_semester ON test_window (semester_id);
