-- Days that differ from the usual: 0 is a day off, more is "one more topic".
CREATE TABLE day_plan (
    day      TEXT PRIMARY KEY,
    minutes  INTEGER NOT NULL CHECK (minutes BETWEEN 0 AND 600),
    note     TEXT                      -- what a day off is for
);
-- Minutes per weekday are settings: minutes_0 is Monday. Without one, daily_minutes counts.
