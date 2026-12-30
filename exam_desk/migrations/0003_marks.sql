-- Marks are stored as text, exactly as typed, so nothing is rounded on the way.

CREATE TABLE mark_component (
    id         INTEGER PRIMARY KEY,
    course_id  TEXT NOT NULL REFERENCES course (id),
    position   INTEGER NOT NULL,
    name       TEXT NOT NULL,
    part       TEXT NOT NULL CHECK (part IN ('internal', 'paper')),
    weight     TEXT NOT NULL,          -- out of 100; may be a fraction like 50/3
    maximum    TEXT NOT NULL,
    score      TEXT,                   -- NULL means not graded yet
    scored_on  TEXT
);
CREATE INDEX mark_component_course ON mark_component (course_id);

ALTER TABLE course ADD COLUMN scheme_source TEXT;  -- NULL means unconfirmed
ALTER TABLE course ADD COLUMN classes_held INTEGER;
ALTER TABLE course ADD COLUMN classes_attended INTEGER;

CREATE TABLE grade (
    letter  TEXT PRIMARY KEY,
    lowest  INTEGER NOT NULL,          -- lowest total that gives this grade
    source  TEXT NOT NULL
);
INSERT INTO grade (letter, lowest, source) VALUES
    ('O',  91, 'Regulations 2021, R 8.1'),
    ('A+', 81, 'Regulations 2021, R 8.1'),
    ('A',  71, 'Regulations 2021, R 8.1'),
    ('B+', 61, 'Regulations 2021, R 8.1'),
    ('B',  56, 'Regulations 2021, R 8.1'),
    ('C',  50, 'Regulations 2021, R 8.1');

-- Results of finished semesters, for the CGPA.
CREATE TABLE semester_result (
    number   INTEGER PRIMARY KEY,
    sgpa     TEXT NOT NULL,
    credits  TEXT NOT NULL
);
