"""The SQLite connection and the migrations that build its tables."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

MIGRATIONS = Path(__file__).parent / "migrations"


class MigrationError(Exception):
    pass


@contextmanager
def open_db(path: Path) -> Iterator[sqlite3.Connection]:
    """Open the database. Save at the end, or undo everything if something failed."""
    con = sqlite3.connect(path)
    try:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        with con:
            yield con
    finally:
        con.close()


def copy_database(source: Path, target: Path) -> None:
    """Make a safe copy, even while the app is running.

    It is written under a temporary name first, so a copy that was cut short
    never looks like a finished one.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    part.unlink(missing_ok=True)
    with closing(sqlite3.connect(source)) as old, closing(sqlite3.connect(part)) as new:
        old.backup(new)
    os.replace(part, target)


def migrate(path: Path, backup_dir: Path, folder: Path = MIGRATIONS) -> list[str]:
    """Run the migrations this database has not had yet. Return their names."""
    path.parent.mkdir(parents=True, exist_ok=True)
    known = {f.stem: f for f in sorted(folder.glob("*.sql"))}

    # isolation_level=None: we write BEGIN and COMMIT ourselves.
    with closing(sqlite3.connect(path, isolation_level=None)) as con:
        con.execute("CREATE TABLE IF NOT EXISTS migration (name TEXT PRIMARY KEY)")
        done = [row[0] for row in con.execute("SELECT name FROM migration ORDER BY name")]
        if done and done[-1] > max(known):
            raise MigrationError(
                f"This database was made by a newer version of Exam Desk ({done[-1]})."
            )
        waiting = [name for name in known if name not in done]
        if waiting and done:
            stamp = datetime.now().strftime("%Y-%m-%d-%H%M%S")
            copy_database(path, backup_dir / "before-migration" / f"{stamp}-{waiting[0]}.db")

        for name in waiting:
            sql = known[name].read_text(encoding="utf8")
            try:
                con.executescript("BEGIN;\n" + sql)
                con.execute("INSERT INTO migration (name) VALUES (?)", (name,))
                con.execute("COMMIT")
            except sqlite3.Error as error:
                if con.in_transaction:
                    con.execute("ROLLBACK")
                raise MigrationError(f"{name} failed, nothing was changed: {error}") from error
    return waiting
