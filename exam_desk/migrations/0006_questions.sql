-- The question bank. This file came after 0012 but keeps its reserved number,
-- so it must not use anything that a later file adds.
ALTER TABLE question ADD COLUMN type TEXT
    CHECK (type IN ('mcq', 'short', 'problem', 'derivation', 'trace', 'design'));
ALTER TABLE question ADD COLUMN exam TEXT;          -- like FT-I
ALTER TABLE question ADD COLUMN year INTEGER;
ALTER TABLE question ADD COLUMN answer TEXT;        -- NULL means missing
ALTER TABLE question ADD COLUMN source TEXT;
ALTER TABLE question ADD COLUMN file TEXT;
ALTER TABLE question ADD COLUMN page TEXT;
ALTER TABLE question ADD COLUMN status TEXT NOT NULL DEFAULT 'unchecked'
    CHECK (status IN ('unchecked', 'checked by me', 'confirmed by faculty'));
ALTER TABLE question ADD COLUMN wrong_reason TEXT;
CREATE INDEX question_topic ON question (topic_id);

CREATE TABLE key_point (
    id           INTEGER PRIMARY KEY,
    question_id  INTEGER NOT NULL REFERENCES question (id) ON DELETE CASCADE,
    position     INTEGER NOT NULL,
    body         TEXT NOT NULL
);
CREATE INDEX key_point_question ON key_point (question_id);

-- Pictures named in the question or answer text. The files are in the unit's folder.
CREATE TABLE question_image (
    id           INTEGER PRIMARY KEY,
    question_id  INTEGER NOT NULL REFERENCES question (id) ON DELETE CASCADE,
    side         TEXT NOT NULL CHECK (side IN ('question', 'answer')),
    position     INTEGER NOT NULL,
    file         TEXT NOT NULL,
    description  TEXT NOT NULL
);
CREATE INDEX question_image_question ON question_image (question_id);
