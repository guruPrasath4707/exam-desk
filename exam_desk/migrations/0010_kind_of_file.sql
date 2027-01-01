-- What a file is, as confirmed in the inbox or on its page. Empty means not said.
ALTER TABLE material ADD COLUMN sort TEXT
    CHECK (sort IN ('paper', 'notes', 'slides', 'book', 'syllabus', 'other'));
