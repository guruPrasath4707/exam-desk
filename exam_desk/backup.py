"""Backups, the JSON export and restoring.

data/backups/daily/             one database copy per day, the last 14
data/backups/manual/            zips made with "Back up now"
data/backups/before-migration/  made by db.migrate
"""

import json
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import date, datetime
from pathlib import Path

from . import db
from .config import Config

KEEP_DAILY = 14
DAILY_NAME = re.compile(r"\d{4}-\d{2}-\d{2}\.db")


class BackupError(Exception):
    pass


# --- Settings kept in the database

def get_setting(config: Config, key: str) -> str | None:
    with db.open_db(config.db_path) as con:
        row = con.execute("SELECT value FROM setting WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def put_setting(config: Config, key: str, value: str | None) -> None:
    with db.open_db(config.db_path) as con:
        if value is None:
            con.execute("DELETE FROM setting WHERE key = ?", (key,))
        else:
            con.execute("INSERT OR REPLACE INTO setting (key, value) VALUES (?, ?)", (key, value))


def second_folder(config: Config) -> str | None:
    return get_setting(config, "second_backup_folder")


def warning(config: Config) -> str | None:
    return get_setting(config, "backup_warning")


def set_second_folder(config: Config, folder: str) -> None:
    """Save where the second copy goes. An empty text switches it off."""
    folder = folder.strip()
    if folder:
        path = Path(folder)
        data = config.db_path.parent.resolve()
        if not path.is_absolute():
            raise BackupError("Write the full path, starting from the drive or /.")
        if not path.is_dir():
            raise BackupError(f"There is no folder at {folder}.")
        if path.resolve().is_relative_to(data):
            raise BackupError("Choose a folder outside the app's own data folder.")
    put_setting(config, "second_backup_folder", folder or None)
    if not folder:
        put_setting(config, "backup_warning", None)


# --- Making backups

def copy_to_second_folder(config: Config, made: Path) -> None:
    """Copy a finished backup to the second folder. A failure becomes a warning."""
    folder = second_folder(config)
    if not folder:
        return
    try:
        target = Path(folder) / made.parent.name
        target.mkdir(exist_ok=True)  # fails if the drive itself is not there
        part = target / (made.name + ".part")
        shutil.copyfile(made, part)
        os.replace(part, target / made.name)
        prune_daily(target)
    except OSError as error:
        put_setting(config, "backup_warning",
                    f"The second backup copy to {folder} failed: {error.strerror or error}")
    else:
        put_setting(config, "backup_warning", None)


def prune_daily(folder: Path) -> None:
    """Keep the newest daily copies. Only touches files named like 2027-01-07.db."""
    copies = sorted(p for p in folder.iterdir() if DAILY_NAME.fullmatch(p.name))
    for old in copies[:-KEEP_DAILY]:
        old.unlink()


def daily_backup(config: Config, today: date) -> Path | None:
    """Make today's copy. Returns None if today already has one."""
    target = config.backup_dir / "daily" / f"{today.isoformat()}.db"
    if target.exists():
        return None
    db.copy_database(config.db_path, target)
    prune_daily(target.parent)
    copy_to_second_folder(config, target)
    return target


def backup_now(config: Config) -> Path:
    """Make one zip with a database copy and the JSON export."""
    folder = config.backup_dir / "manual"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M%S")
    target = folder / f"exam-desk-{stamp}.zip"
    extra = 2
    while target.exists():
        target = folder / f"exam-desk-{stamp}-{extra}.zip"
        extra += 1

    part = target.with_name(target.name + ".part")
    with tempfile.TemporaryDirectory() as temp:
        copy = Path(temp) / "exam_desk.db"
        db.copy_database(config.db_path, copy)
        with db.open_db(copy) as con:  # export the copy, so both files match
            data = export_data(con)
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(copy, "exam_desk.db")
            z.writestr("export.json", json.dumps(data, indent=2, ensure_ascii=False))
    os.replace(part, target)
    copy_to_second_folder(config, target)
    return target


def export_data(con: sqlite3.Connection) -> dict:
    """Every table as plain lists, for reading without this app."""
    names = [r["name"] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
        " AND name NOT LIKE 'sqlite_%' AND name <> 'migration' ORDER BY name")]
    return {
        "app": "exam-desk",
        "exported_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "migrations": [r["name"] for r in con.execute("SELECT name FROM migration ORDER BY name")],
        "tables": {
            name: [dict(r) for r in con.execute(f'SELECT * FROM "{name}" ORDER BY rowid')]
            for name in names
        },
    }


# --- Restoring

def has_data(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        with db.open_db(path) as con:
            tables = export_data(con)["tables"]
    except sqlite3.Error:
        return True  # unknown file: do not write over it
    return any(rows for name, rows in tables.items() if name != "setting")


def restore(source: Path, target: Path, backup_dir: Path) -> None:
    """Put a backup (.zip or .db) in place of an empty or missing database."""
    if has_data(target):
        raise BackupError(f"{target} already has data. Move it away first, then restore.")

    with tempfile.TemporaryDirectory() as temp:
        copy = Path(temp) / "exam_desk.db"
        try:
            if source.suffix == ".zip":
                with zipfile.ZipFile(source) as z:
                    copy.write_bytes(z.read("exam_desk.db"))
            else:
                shutil.copyfile(source, copy)
            with db.open_db(copy) as con:
                damage = con.execute("PRAGMA integrity_check").fetchone()[0]
                con.execute("SELECT count(*) FROM course")
        except (OSError, KeyError, zipfile.BadZipFile, sqlite3.Error) as error:
            raise BackupError(f"{source} is not an Exam Desk backup: {error}") from error
        if damage != "ok":
            raise BackupError(f"{source} is damaged: {damage}")
        # Bring an older backup up to date before it touches the real place.
        try:
            db.migrate(copy, Path(temp) / "backups")
        except db.MigrationError as error:
            raise BackupError(str(error)) from error
        db.copy_database(copy, target)
