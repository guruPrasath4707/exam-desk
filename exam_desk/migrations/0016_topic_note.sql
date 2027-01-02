-- What the owner wants to try with a topic that stays weak.
CREATE TABLE topic_note (
    topic_id    TEXT PRIMARY KEY REFERENCES topic (id),
    body        TEXT NOT NULL,
    written_on  TEXT NOT NULL
);
