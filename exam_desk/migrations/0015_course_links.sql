-- Links for a whole course, like a site with past papers. Only the address is kept.
CREATE TABLE course_link (
    id         INTEGER PRIMARY KEY,
    course_id  TEXT NOT NULL REFERENCES course (id),
    title      TEXT NOT NULL,
    url        TEXT NOT NULL,
    UNIQUE (course_id, url)
);
