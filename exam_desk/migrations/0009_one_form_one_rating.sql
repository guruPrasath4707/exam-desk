-- Each rating form carries its own id, so sending the same form twice saves one rating.
-- Older ratings have none.
ALTER TABLE topic_check ADD COLUMN form_id TEXT;
CREATE UNIQUE INDEX topic_check_form ON topic_check (form_id);
