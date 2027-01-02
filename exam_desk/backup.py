"""Backups, the JSON export and restoring.

The same layout is used in data/backups/ and in the second folder:

files/current/    a complete copy of all your files; never expires
files/deleted/    files you deleted or replaced, by date, for 14 days
daily/            one database copy per day, the last 14
manual/           zips made with "Back up now"; each holds everything
files/kept.json   files that vanished many at once and are therefore kept

The second folder also has exam-desk-install.txt, which says whose it is.

data/backups/before-migration/ is made by db.migrate.
"""

import json
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import zipfile
from datetime import date, datetime
from pathlib import Path

from . import db
from .config import Config

KEEP_DAILY = 14  # database copies
KEEP_DELETED_DAYS = 14
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
INSTALL_FILE = "exam-desk-install.txt"
INBOX = "inbox"  # inside sources-private: new files that are not filed yet
LOCK = threading.RLock()  # one backup at a time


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


def set_second_folder(config: Config, folder: str, today: date) -> None:
    """Save where the second copy goes and fill it. An empty text switches it off."""
    folder = folder.strip()
    if folder:
        path = Path(folder)
        if not path.is_absolute():
            raise BackupError("Write the full path, starting from the drive or /.")
        if not path.is_dir():
            raise BackupError(f"There is no folder at {folder}.")
        for ours in (config.db_path.parent, config.sources_dir):
            if path.resolve().is_relative_to(ours.resolve()):
                raise BackupError("Choose a folder outside the app's own folders.")
    with LOCK:
        if folder:
            try:
                claim(config, path)
            except OSError as error:
                raise BackupError(f"Cannot use {folder}: {error.strerror or error}") from error
        put_setting(config, "second_backup_folder", folder or None)
        copy_everything(config, today)


def claim(config: Config, folder: Path) -> None:
    """Make sure this folder is ours, or free. Changes nothing if it is not."""
    install_id = get_setting(config, "install_id")
    owner = folder / INSTALL_FILE
    if owner.exists():
        if owner.read_text(encoding="utf8").strip() != install_id:
            raise BackupError(
                f"{folder} holds the backup of another install. Nothing in it was changed. "
                f"To continue that install, restore it first: python -m exam_desk restore "
                f'"{folder}". Otherwise choose an empty folder.')
    elif holds_backup(folder):
        raise BackupError(
            f"{folder} holds a backup that does not say which install it belongs to. "
            "Nothing in it was changed. If you need it, restore it. "
            "Then choose an empty folder for new backups.")
    else:
        owner.write_text(install_id + "\n", encoding="utf8")


def holds_backup(folder: Path) -> bool:
    return bool(
        list_files(folder / "files" / "current") or list_files(folder / "files" / "deleted")
        or any(DAY.fullmatch(p.stem) for p in folder.glob("daily/*.db"))
        or any(folder.glob("manual/exam-desk-*.zip")))


# --- Copying files

def source_folders(config: Config) -> dict[str, Path]:
    """What gets backed up, and the name it has inside a backup."""
    return {"sources-private": config.sources_dir, "semesters": config.semesters_dir}


def list_files(folder: Path) -> set[Path]:
    """All files under a folder, as paths relative to it."""
    def stop(error: OSError):
        raise error  # a folder we cannot open must not look like an empty one

    if not folder.is_dir():
        return set()
    return {Path(place, name).relative_to(folder)
            for place, _, names in os.walk(folder, onerror=stop)
            for name in names if Path(place, name).is_file()}


def same_content(a: Path, b: Path) -> bool:
    """Reads both files, every time.

    Python's filecmp remembers earlier answers by size and time. Files written close
    together can share both, mostly on Windows, and then different files count as equal.
    """
    if a.stat().st_size != b.stat().st_size:
        return False
    with open(a, "rb") as one, open(b, "rb") as two:
        while part := one.read(1 << 20):
            if part != two.read(1 << 20):
                return False
    return True


def same(a: Path, b: Path) -> bool:
    one, two = a.stat(), b.stat()
    if one.st_size != two.st_size:
        return False
    # USB drives round times, so a different time alone proves nothing.
    return one.st_mtime_ns == two.st_mtime_ns or same_content(a, b)


def copy_file(source: Path, target: Path, old_goes_to: Path | None = None) -> None:
    """Copy under a temporary name, so a cut-off copy never looks finished.

    The old version is set aside only after the new one has been read in full.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    shutil.copyfile(source, part)
    times = source.stat()
    os.utime(part, ns=(times.st_atime_ns, times.st_mtime_ns))
    if old_goes_to and target.exists():
        set_aside(target, old_goes_to)
    os.replace(part, target)


def set_aside(file: Path, target: Path) -> None:
    """Move a deleted or replaced file away without losing one already there."""
    target.parent.mkdir(parents=True, exist_ok=True)
    free, number = target, 2
    while free.exists():
        free = target.with_name(f"{target.stem}-{number}{target.suffix}")
        number += 1
    os.replace(file, free)


def vanished_many(gone: set, backed_up: set) -> bool:
    """More than half at once is more likely an accident than a wish."""
    return len(gone) * 2 > len(backed_up)


def stays(paths: set[Path]) -> set[Path]:
    return {path for path in paths if path.parts[0] != INBOX}


def copy_files(config: Config, backups: Path, today: date) -> list[str]:
    """Make backups/files/current equal to your files. Return what went wrong.

    Deleted files are set aside and expire. But if more than half vanish at once,
    they stay in the copy, listed in kept.json. Without that list they would fall
    below half as soon as enough new files arrive, and expire after all.
    """
    problems = []
    deleted = backups / "files" / "deleted"
    kept_file = backups / "files" / "kept.json"
    try:
        kept = set(json.loads(kept_file.read_text(encoding="utf8"))) if kept_file.exists() else set()
    except (OSError, ValueError, TypeError) as error:
        return [f"{kept_file} could not be read, so no files were copied or removed: {error}"]

    for name, source in source_folders(config).items():
        copy = backups / "files" / "current" / name
        try:
            ours, copied = list_files(source), list_files(copy)
        except OSError as error:
            problems.append(f"{name} could not be read, so nothing in its copy was changed: "
                            f"{error.strerror or error}")
            continue

        gone = copied - ours
        kept_here = {path for path in gone if f"{name}/{path.as_posix()}" in kept}
        newly_gone = gone - kept_here
        # Files leave the inbox when they are filed, so that is never an accident.
        if vanished_many(stays(newly_gone), stays(copied - kept_here)):
            kept_here, newly_gone = gone, set()
        # Save the list before anything moves.
        kept = {k for k in kept if not k.startswith(name + "/")} | {
            f"{name}/{path.as_posix()}" for path in kept_here}
        try:
            save_kept(kept_file, kept)
        except OSError as error:
            problems.append(f"{kept_file}: {error.strerror or error}")
            continue
        if kept_here:
            number = len(kept_here)
            problems.append(
                f"{number} file{'' if number == 1 else 's'} vanished from {name}, more than half "
                f"at once, so the copies were kept in {copy}. Put them back, or delete them "
                "there too if you meant it")

        # Gone files first: a file may have become a folder with the same name.
        for path in sorted(newly_gone):
            try:
                set_aside(copy / path, deleted / today.isoformat() / name / path)
            except OSError as error:
                problems.append(f"{name}/{path.as_posix()}: {error.strerror or error}")
        remove_empty_folders(copy)

        for path in sorted(ours):
            try:
                if path not in copied or not same(source / path, copy / path):
                    copy_file(source / path, copy / path, deleted / today.isoformat() / name / path)
            except OSError as error:
                problems.append(f"{name}/{path.as_posix()}: {error.strerror or error}")

    if deleted.is_dir():
        for day in list(deleted.iterdir()):
            if DAY.fullmatch(day.name) and (
                    today - date.fromisoformat(day.name)).days > KEEP_DELETED_DAYS:
                shutil.rmtree(day)
    return problems


def save_kept(file: Path, kept: set[str]) -> None:
    if not kept:
        file.unlink(missing_ok=True)
        return
    file.parent.mkdir(parents=True, exist_ok=True)
    part = file.with_name(file.name + ".part")
    part.write_text(json.dumps(sorted(kept), indent=2, ensure_ascii=False), encoding="utf8")
    os.replace(part, file)


def remove_empty_folders(folder: Path) -> None:
    for path in sorted(folder.rglob("*"), reverse=True):  # deepest first
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()


# --- Making backups

def copy_everything(config: Config, today: date, made: Path | None = None) -> None:
    """Copy all files, then repeat it all in the second folder.

    Problems become a warning on every page. They never stop the other copies.
    """
    problems = copy_files(config, config.backup_dir, today)
    second = second_folder(config)
    if second:
        try:
            problems += [f"In the second folder: {p}" for p in second_copy(
                config, Path(second), today, made)]
        except BackupError as error:
            problems.append(f"The second backup copy was not made. {error}".rstrip("."))
        except OSError as error:
            problems.append(f"The second backup copy to {second} failed: {error.strerror or error}")
    # The two copies usually hit the same problem; the first few tell enough.
    text = "; ".join(problems[:3])
    if len(problems) > 3:
        text += f"; and {len(problems) - 3} more"
    put_setting(config, "backup_warning", text or None)


def second_copy(config: Config, second: Path, today: date, made: Path | None) -> list[str]:
    if not second.is_dir():
        raise FileNotFoundError(2, "the folder is not there")
    claim(config, second)  # each time: another drive may have the same letter
    daily = second / "daily" / f"{today.isoformat()}.db"
    if not daily.exists():
        db.copy_database(config.db_path, daily)
        prune_daily(daily.parent)
    if made is not None:
        copy_file(made, second / "manual" / made.name)
    return copy_files(config, second, today)


def prune_daily(folder: Path) -> None:
    """Keep the newest daily copies. Only touches files named like 2027-01-07.db."""
    copies = sorted(p for p in folder.glob("*.db") if DAY.fullmatch(p.stem))
    for old in copies[:-KEEP_DAILY]:
        old.unlink()


def daily_backup(config: Config, today: date) -> Path | None:
    """Make today's backup. Returns None if today already has one."""
    target = config.backup_dir / "daily" / f"{today.isoformat()}.db"
    with LOCK:
        if target.exists():
            return None
        db.copy_database(config.db_path, target)
        prune_daily(target.parent)
        copy_everything(config, today)
    return target


def backup_now(config: Config) -> Path:
    """Make one zip that holds everything: database, JSON export and all files."""
    folder = config.backup_dir / "manual"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M%S")
    with LOCK:
        copy_files(config, config.backup_dir, date.today())
        target, extra = folder / f"exam-desk-{stamp}.zip", 2
        while target.exists():
            target, extra = folder / f"exam-desk-{stamp}-{extra}.zip", extra + 1

        part = target.with_name(target.name + ".part")
        with tempfile.TemporaryDirectory() as temp:
            copy = Path(temp) / "exam_desk.db"
            db.copy_database(config.db_path, copy)
            with db.open_db(copy) as con:  # export the copy, so both match
                data = export_data(con)
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
                z.write(copy, "exam_desk.db")
                z.writestr("export.json", json.dumps(data, indent=2, ensure_ascii=False))
                current = config.backup_dir / "files" / "current"
                for path in sorted(list_files(current)):
                    z.write(current / path, "files/current/" + path.as_posix())
        os.replace(part, target)
        copy_everything(config, date.today(), target)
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

# These are filled when a database is made, so they do not count as your data.
BUILT_IN = ("setting", "grade")


def has_data(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        with db.open_db(path) as con:
            tables = export_data(con)["tables"]
    except sqlite3.Error:
        return True  # unknown file: do not write over it
    return any(rows for name, rows in tables.items() if name not in BUILT_IN)


def newest_database(folder: Path) -> Path:
    """The newest daily copy or zip in a backup folder. Their names hold the date."""
    found = [(p.stem, "", p) for p in folder.glob("daily/*.db") if DAY.fullmatch(p.stem)]
    for p in folder.glob("manual/exam-desk-*.zip"):
        stamp = p.stem.removeprefix("exam-desk-")
        found.append((stamp[:10], stamp, p))  # on the same day, a zip is the later one
    if not found:
        raise BackupError(f"{folder} has no database copy in daily/ or manual/.")
    return max(found)[2]


def restore(source: Path, config: Config) -> int:
    """Restore a backup folder, a zip, or a single database copy.

    Never writes over data or over a different file. Everything is checked
    before anything is written. Returns the number of files restored.
    """
    if has_data(config.db_path):
        raise BackupError(f"{config.db_path} already has data. Move it away first, then restore.")

    with tempfile.TemporaryDirectory() as temp:
        copy = Path(temp) / "exam_desk.db"
        files = None
        database = newest_database(source) if source.is_dir() else source
        try:
            if database.suffix == ".zip":
                with zipfile.ZipFile(database) as z:
                    # extractall drops ".." and drive letters from names.
                    z.extractall(Path(temp) / "zip")
                shutil.copyfile(Path(temp) / "zip" / "exam_desk.db", copy)
                files = Path(temp) / "zip" / "files" / "current"
            else:
                shutil.copyfile(database, copy)
            with db.open_db(copy) as con:
                damage = con.execute("PRAGMA integrity_check").fetchone()[0]
                con.execute("SELECT count(*) FROM course")
        except (OSError, zipfile.BadZipFile, sqlite3.Error) as error:
            raise BackupError(f"{database} is not an Exam Desk backup: {error}") from error
        if damage != "ok":
            raise BackupError(f"{database} is damaged: {damage}")
        # Bring an older backup up to date before it touches the real place.
        try:
            db.migrate(copy, Path(temp) / "backups")
        except db.MigrationError as error:
            raise BackupError(str(error)) from error

        if source.is_dir():
            files = source / "files" / "current"
        waiting = files_to_restore(files, config) if files else []
        for old, new in waiting:
            copy_file(old, new)
        db.copy_database(copy, config.db_path)
    return len(waiting)


def files_to_restore(files: Path, config: Config) -> list[tuple[Path, Path]]:
    waiting, different = [], []
    for name, folder in source_folders(config).items():
        for path in sorted(list_files(files / name)):
            old, new = files / name / path, folder / path
            if not new.exists():
                waiting.append((old, new))
            elif not new.is_file() or not same_content(old, new):
                different.append(str(new))
    if different:
        raise BackupError(
            "These files are here already and differ from the backup. Nothing was restored. "
            "Move them away first: " + ", ".join(different))
    return waiting
