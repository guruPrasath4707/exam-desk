-- Files and links of a unit. A file stays where it is; only its place is kept here.
CREATE TABLE material (
    id            INTEGER PRIMARY KEY,
    unit_id       TEXT NOT NULL REFERENCES unit (id),
    topic_id      TEXT REFERENCES topic (id),
    kind          TEXT NOT NULL CHECK (kind IN ('file', 'link', 'visual')),
    title         TEXT NOT NULL,
    path          TEXT UNIQUE,          -- inside sources-private, for files
    fingerprint   TEXT,                 -- finds a file again after its folder moved
    url           TEXT,                 -- for links and visuals
    source        TEXT NOT NULL,
    dated_on      TEXT,
    campus        TEXT,
    faculty       TEXT,
    status        TEXT NOT NULL DEFAULT 'unchecked'
                  CHECK (status IN ('unchecked', 'checked by me', 'confirmed by faculty')),
    wrong_reason  TEXT,                 -- not NULL hides the item until it is fixed
    added_on      TEXT NOT NULL,
    CHECK ((kind = 'file') = (path IS NOT NULL)),
    CHECK ((kind = 'file') = (url IS NULL))
);
CREATE INDEX material_unit ON material (unit_id);

-- What the unit still lacks, as written by the owner or a summary text.
CREATE TABLE missing_item (
    id       INTEGER PRIMARY KEY,
    unit_id  TEXT NOT NULL REFERENCES unit (id),
    body     TEXT NOT NULL,
    done_on  TEXT
);
CREATE INDEX missing_item_unit ON missing_item (unit_id);

ALTER TABLE note_point ADD COLUMN wrong_reason TEXT;
