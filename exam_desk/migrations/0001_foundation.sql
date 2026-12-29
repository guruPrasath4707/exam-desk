-- Ids are written by hand in the semester file and never change.

CREATE TABLE regulation (
    id    TEXT PRIMARY KEY,
    name  TEXT NOT NULL
);

CREATE TABLE semester (
    id             TEXT PRIMARY KEY,
    regulation_id  TEXT NOT NULL REFERENCES regulation (id),
    number         INTEGER NOT NULL,
    name           TEXT NOT NULL,
    starts_on      TEXT,              -- dates are stored as 2027-01-07
    ends_on        TEXT,
    status         TEXT NOT NULL CHECK (status IN ('past', 'current', 'archived'))
);

CREATE TABLE course (
    id                TEXT PRIMARY KEY,
    semester_id       TEXT NOT NULL REFERENCES semester (id),
    position          INTEGER NOT NULL,
    code              TEXT,           -- NULL means not known yet
    code_confirmed    INTEGER NOT NULL DEFAULT 0 CHECK (code_confirmed IN (0, 1)),
    name              TEXT NOT NULL,
    credits           NUMERIC,
    syllabus_version  TEXT,
    source            TEXT
);

CREATE TABLE unit (
    id         TEXT PRIMARY KEY,
    course_id  TEXT NOT NULL REFERENCES course (id),
    number     INTEGER NOT NULL,
    title      TEXT,
    syllabus   TEXT,                  -- the official wording
    source     TEXT,
    -- Set on the unit page, never by the semester file.
    started    INTEGER NOT NULL DEFAULT 0 CHECK (started IN (0, 1))
);

CREATE TABLE topic (
    id        TEXT PRIMARY KEY,
    unit_id   TEXT NOT NULL REFERENCES unit (id),
    position  INTEGER NOT NULL,
    title     TEXT NOT NULL
);

-- One point of a unit summary or formula sheet. Filled in Phase 2.
CREATE TABLE note_point (
    id        INTEGER PRIMARY KEY,
    unit_id   TEXT NOT NULL REFERENCES unit (id),
    topic_id  TEXT REFERENCES topic (id),
    kind      TEXT NOT NULL CHECK (kind IN ('summary', 'formula')),
    position  INTEGER NOT NULL,
    body      TEXT NOT NULL,
    file      TEXT NOT NULL,
    page      TEXT NOT NULL,
    status    TEXT NOT NULL DEFAULT 'unchecked'
              CHECK (status IN ('unchecked', 'checked by me', 'confirmed by faculty'))
);

-- Exam questions. Filled in Phase 3.
CREATE TABLE question (
    id        INTEGER PRIMARY KEY,
    unit_id   TEXT NOT NULL REFERENCES unit (id),
    topic_id  TEXT REFERENCES topic (id),
    body      TEXT NOT NULL,
    marks     INTEGER NOT NULL CHECK (marks > 0)
);

CREATE TABLE setting (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);

CREATE INDEX course_semester ON course (semester_id);
CREATE INDEX unit_course ON unit (course_id);
CREATE INDEX topic_unit ON topic (unit_id);
CREATE INDEX note_point_unit ON note_point (unit_id);
CREATE INDEX question_unit ON question (unit_id);
