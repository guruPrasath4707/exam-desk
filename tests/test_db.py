import sqlite3

import pytest

from exam_desk import db


def test_migrating_twice_changes_nothing(config):
    first = db.migrate(config.db_path, config.backup_dir)
    assert first[0] == "0001_foundation"
    assert db.migrate(config.db_path, config.backup_dir) == []


def test_a_failed_migration_leaves_the_database_as_it_was(ready, tmp_path):
    folder = tmp_path / "migrations"
    folder.mkdir()
    for path in db.MIGRATIONS.glob("*.sql"):
        (folder / path.name).write_text(path.read_text(encoding="utf8"), encoding="utf8")
    (folder / "9999_broken.sql").write_text("CREATE TABLE half (id TEXT); SELECT nonsense;")
    with pytest.raises(db.MigrationError, match="9999_broken"):
        db.migrate(ready.db_path, ready.backup_dir, folder)
    with db.open_db(ready.db_path) as con:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master")]
    assert "half" not in tables


def test_an_existing_database_is_backed_up_before_a_migration(ready, tmp_path):
    folder = tmp_path / "migrations"
    folder.mkdir()
    (folder / "9998_more.sql").write_text("CREATE TABLE more (id TEXT);")
    db.migrate(ready.db_path, ready.backup_dir, folder)
    copies = list((ready.backup_dir / "before-migration").glob("*.db"))
    assert len(copies) == 1
    with db.open_db(copies[0]) as con:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master")]
    assert "course" in tables and "more" not in tables


def test_a_new_database_needs_no_backup_first(config):
    db.migrate(config.db_path, config.backup_dir)
    assert not (config.backup_dir / "before-migration").exists()


def test_refuses_a_database_made_by_a_newer_version(ready):
    with db.open_db(ready.db_path) as con:
        con.execute("INSERT INTO migration (name) VALUES ('9999_future')")
    with pytest.raises(db.MigrationError, match="newer"):
        db.migrate(ready.db_path, ready.backup_dir)


def test_changes_are_undone_when_something_fails(ready):
    with pytest.raises(RuntimeError):
        with db.open_db(ready.db_path) as con:
            con.execute("INSERT INTO regulation (id, name) VALUES ('r', 'R')")
            raise RuntimeError
    with db.open_db(ready.db_path) as con:
        assert con.execute("SELECT count(*) FROM regulation").fetchone()[0] == 0


def test_links_between_tables_are_enforced(ready):
    with pytest.raises(sqlite3.IntegrityError):
        with db.open_db(ready.db_path) as con:
            con.execute(
                "INSERT INTO unit (id, course_id, number) VALUES ('u', 'no-such-course', 1)"
            )


def test_every_install_gets_its_own_id_and_keeps_it(ready, tmp_path):
    def install_id(path):
        with db.open_db(path) as con:
            return con.execute("SELECT value FROM setting WHERE key = 'install_id'").fetchone()[0]

    first = install_id(ready.db_path)
    db.migrate(ready.db_path, ready.backup_dir)
    assert install_id(ready.db_path) == first and len(first) == 32
    db.migrate(tmp_path / "other.db", tmp_path / "b")
    assert install_id(tmp_path / "other.db") != first


def test_the_app_builds_its_database_on_the_first_start(config):
    """Page tests start from a finished copy, so this one starts from nothing."""
    from exam_desk.web import create_app

    create_app(config)
    with db.open_db(config.db_path) as con:
        done = {row["name"] for row in con.execute("SELECT name FROM migration")}
    assert done == {file.stem for file in db.MIGRATIONS.glob("*.sql")}
