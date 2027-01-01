-- Parts of the marks that are handed in or shown, like a project or a practical.
CREATE TABLE deadline (
    component_id  INTEGER PRIMARY KEY REFERENCES mark_component (id) ON DELETE CASCADE,
    due_on        TEXT NOT NULL
);
CREATE TABLE step (
    id            INTEGER PRIMARY KEY,
    component_id  INTEGER NOT NULL REFERENCES mark_component (id) ON DELETE CASCADE,
    position      INTEGER NOT NULL,
    title         TEXT NOT NULL,
    minutes       INTEGER NOT NULL CHECK (minutes BETWEEN 5 AND 600),  -- your estimate
    done_on       TEXT
);
CREATE INDEX step_component ON step (component_id);
CREATE TABLE step_work (
    id         INTEGER PRIMARY KEY,
    step_id    INTEGER NOT NULL REFERENCES step (id) ON DELETE CASCADE,
    worked_on  TEXT NOT NULL,
    minutes    INTEGER NOT NULL CHECK (minutes BETWEEN 0 AND 600),
    finished   INTEGER NOT NULL CHECK (finished IN (0, 1)),
    form_id    TEXT UNIQUE             -- the same form sent twice counts once
);
CREATE INDEX step_work_step ON step_work (step_id);
