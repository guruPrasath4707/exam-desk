-- Names this install, so its backups are never mixed with another one's.
-- A restored database keeps its id, because it continues the same install.
INSERT INTO setting (key, value) VALUES ('install_id', lower(hex(randomblob(16))));
