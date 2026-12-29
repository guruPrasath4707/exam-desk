import json
import os
import shutil
import zipfile
from datetime import date, timedelta

import pytest

from exam_desk import backup, db
from exam_desk.config import Config
from exam_desk.semester import load_semester_file

from tests.conftest import EXAMPLE


@pytest.fixture
def filled(ready):
    with db.open_db(ready.db_path) as con:
        load_semester_file(con, EXAMPLE)
    return ready


def everything(path):
    with db.open_db(path) as con:
        return backup.export_data(con)["tables"]


@pytest.fixture
def new_laptop(tmp_path):
    """Another, empty installation."""
    home = tmp_path / "new-laptop"
    return Config("k", "s", home / "data" / "exam_desk.db", home / "sources-private")


def write(path, text="text"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf8")
    return path


def files_in(folder):
    return {p.relative_to(folder).as_posix(): p.read_text(encoding="utf8")
            for p in folder.rglob("*") if p.is_file()}


def run_days(config, first, days):
    for n in range(days):
        backup.daily_backup(config, first + timedelta(days=n))


# --- Restoring the database

def test_a_backup_restores_into_an_empty_database(filled, new_laptop):
    made = backup.backup_now(filled)
    db.migrate(new_laptop.db_path, new_laptop.backup_dir)
    backup.restore(made, new_laptop)
    assert everything(new_laptop.db_path) == everything(filled.db_path)
    assert len(everything(new_laptop.db_path)["course"]) == 2


def test_a_backup_restores_where_no_database_exists(filled, new_laptop):
    backup.restore(backup.backup_now(filled), new_laptop)
    assert everything(new_laptop.db_path) == everything(filled.db_path)


def test_a_single_daily_database_restores_too(filled, today, new_laptop):
    backup.restore(backup.daily_backup(filled, today), new_laptop)
    assert everything(new_laptop.db_path) == everything(filled.db_path)


def test_restore_never_writes_over_data(filled):
    made = backup.backup_now(filled)
    before = everything(filled.db_path)
    with pytest.raises(backup.BackupError, match="has data"):
        backup.restore(made, filled)
    assert everything(filled.db_path) == before


@pytest.mark.parametrize("name", ["notes.db", "notes.zip"])
def test_restore_refuses_a_file_that_is_not_a_backup(tmp_path, name, new_laptop):
    with pytest.raises(backup.BackupError):
        backup.restore(write(tmp_path / name, "not a backup"), new_laptop)
    assert not new_laptop.db_path.exists()


def test_restore_refuses_a_folder_that_is_not_a_backup(tmp_path, new_laptop):
    with pytest.raises(backup.BackupError, match="no database"):
        backup.restore(tmp_path, new_laptop)


# --- Files

def test_an_old_file_is_still_in_the_backup_after_14_days(filled, new_laptop):
    write(filled.sources_dir / "C1" / "unit-1" / "old.pdf", "added on day 1")
    write(filled.semesters_dir / "s.yaml", "semester")
    run_days(filled, date(2030, 1, 1), 40)

    backup.restore(filled.backup_dir, new_laptop)
    assert files_in(new_laptop.sources_dir) == {"C1/unit-1/old.pdf": "added on day 1"}
    assert files_in(new_laptop.semesters_dir) == {"s.yaml": "semester"}
    assert everything(new_laptop.db_path)["course"] == everything(filled.db_path)["course"]


def test_an_old_file_is_still_in_the_second_folder_after_14_days(filled, new_laptop, tmp_path):
    second = tmp_path / "usb"
    second.mkdir()
    backup.set_second_folder(filled, str(second), date(2030, 1, 1))
    write(filled.sources_dir / "old.pdf", "added on day 1")
    run_days(filled, date(2030, 1, 1), 40)

    backup.restore(second, new_laptop)
    assert files_in(new_laptop.sources_dir) == {"old.pdf": "added on day 1"}
    assert len(everything(new_laptop.db_path)["course"]) == 2


def test_a_zip_made_now_holds_and_restores_every_file(filled, new_laptop):
    write(filled.sources_dir / "C1" / "a b é.pdf", "one")
    write(filled.semesters_dir / "s.yaml", "two")
    backup.restore(backup.backup_now(filled), new_laptop)
    assert files_in(new_laptop.sources_dir) == {"C1/a b é.pdf": "one"}
    assert files_in(new_laptop.semesters_dir) == {"s.yaml": "two"}


def test_a_deleted_file_is_kept_for_14_days_then_goes(filled):
    file = write(filled.sources_dir / "C1" / "gone.pdf")
    backup.daily_backup(filled, date(2030, 1, 1))
    write(filled.sources_dir / "stays.pdf")
    file.unlink()
    backup.daily_backup(filled, date(2030, 1, 2))
    files = filled.backup_dir / "files"
    assert set(files_in(files / "current")) == {"sources-private/stays.pdf"}
    kept = files / "deleted" / "2030-01-02" / "sources-private" / "C1" / "gone.pdf"
    assert kept.exists()
    backup.daily_backup(filled, date(2030, 1, 16))
    assert kept.exists()
    backup.daily_backup(filled, date(2030, 1, 17))
    assert not kept.exists()
    assert set(files_in(files / "current")) == {"sources-private/stays.pdf"}


def test_the_old_version_of_a_changed_file_is_kept_for_a_while(filled):
    file = write(filled.sources_dir / "n.md", "first")
    backup.daily_backup(filled, date(2030, 1, 1))
    write(file, "second version")
    backup.daily_backup(filled, date(2030, 1, 2))
    files = filled.backup_dir / "files"
    assert files_in(files / "current") == {"sources-private/n.md": "second version"}
    assert files_in(files / "deleted") == {"2030-01-02/sources-private/n.md": "first"}


def test_two_changes_in_one_day_keep_both_old_versions(filled):
    file = write(filled.sources_dir / "n.md", "1")
    for text in ("22", "333"):
        backup.backup_now(filled)
        write(file, text)
    backup.backup_now(filled)
    assert sorted(files_in(filled.backup_dir / "files" / "deleted").values()) == ["1", "22"]


@pytest.mark.parametrize("how", ["emptied", "gone"])
def test_if_the_whole_folder_vanishes_the_copies_stay_and_you_are_warned(filled, how):
    file = write(filled.sources_dir / "a.pdf", "precious")
    backup.daily_backup(filled, date(2030, 1, 1))
    file.unlink()
    if how == "gone":
        filled.sources_dir.rmdir()
    run_days(filled, date(2030, 1, 2), 30)
    assert files_in(filled.backup_dir / "files" / "current") == {
        "sources-private/a.pdf": "precious"}
    assert "sources-private" in backup.warning(filled)


def test_a_file_may_become_a_folder(filled):
    path = write(filled.sources_dir / "x", "file")
    write(filled.sources_dir / "other")
    backup.daily_backup(filled, date(2030, 1, 1))
    path.unlink()
    write(path / "inside.txt", "folder")
    backup.daily_backup(filled, date(2030, 1, 2))
    assert backup.warning(filled) is None
    current = files_in(filled.backup_dir / "files" / "current")
    assert current["sources-private/x/inside.txt"] == "folder"


def test_one_unreadable_file_does_not_stop_the_others(filled, monkeypatch):
    write(filled.sources_dir / "bad.pdf")
    write(filled.sources_dir / "good.pdf")
    real = backup.shutil.copyfile

    def copyfile(source, target):
        if "bad.pdf" in str(source):
            raise PermissionError(13, "Permission denied")
        return real(source, target)

    monkeypatch.setattr(backup.shutil, "copyfile", copyfile)
    assert backup.daily_backup(filled, date(2030, 1, 1)).exists()
    assert set(files_in(filled.backup_dir / "files" / "current")) == {"sources-private/good.pdf"}
    assert "bad.pdf" in backup.warning(filled)


def test_a_changed_file_that_cannot_be_read_keeps_its_old_copy(filled, monkeypatch):
    file = write(filled.sources_dir / "a.pdf", "old")
    backup.daily_backup(filled, date(2030, 1, 1))
    write(file, "new text")

    def locked(source, target):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(backup.shutil, "copyfile", locked)
    run_days(filled, date(2030, 1, 2), 30)
    assert files_in(filled.backup_dir / "files" / "current") == {"sources-private/a.pdf": "old"}
    assert "a.pdf" in backup.warning(filled)


def test_a_folder_that_cannot_be_opened_does_not_count_as_deleted(filled, monkeypatch):
    write(filled.sources_dir / "open" / "a.pdf")
    write(filled.sources_dir / "locked" / "b.pdf")
    backup.daily_backup(filled, date(2030, 1, 1))
    real = os.scandir

    def scandir(path):
        if str(path) == str(filled.sources_dir / "locked"):
            raise PermissionError(13, "Permission denied", str(path))
        return real(path)

    monkeypatch.setattr(os, "scandir", scandir)
    run_days(filled, date(2030, 1, 2), 30)
    current = files_in(filled.backup_dir / "files" / "current")
    assert set(current) == {"sources-private/open/a.pdf", "sources-private/locked/b.pdf"}
    assert "sources-private" in backup.warning(filled)


def test_backing_up_never_changes_your_files(filled):
    file = write(filled.sources_dir / "a.pdf")
    before = file.stat().st_mtime_ns
    run_days(filled, date(2030, 1, 1), 3)
    assert file.stat().st_mtime_ns == before
    assert files_in(filled.sources_dir) == {"a.pdf": "text"}


def test_restore_refuses_to_replace_a_different_file(filled, new_laptop):
    write(filled.sources_dir / "a.pdf", "from the backup")
    made = backup.backup_now(filled)
    write(new_laptop.sources_dir / "a.pdf", "newer work")
    with pytest.raises(backup.BackupError, match="a.pdf"):
        backup.restore(made, new_laptop)
    assert files_in(new_laptop.sources_dir) == {"a.pdf": "newer work"}
    assert not new_laptop.db_path.exists()


def test_restoring_only_a_lost_database_leaves_equal_files_alone(filled):
    write(filled.sources_dir / "a.pdf")
    backup.daily_backup(filled, date(2030, 1, 1))
    filled.db_path.unlink()
    backup.restore(filled.backup_dir, filled)
    assert len(everything(filled.db_path)["course"]) == 2


# --- What a backup contains and how long it is kept

def test_the_zip_holds_the_database_and_readable_json(filled):
    with zipfile.ZipFile(backup.backup_now(filled)) as z:
        assert sorted(z.namelist()) == ["exam_desk.db", "export.json"]
        data = json.loads(z.read("export.json"))
    assert data["tables"]["course"][0]["name"] == "Theory of Tea"
    assert data["migrations"] == ["0001_foundation"]


def test_two_backups_in_one_second_do_not_overwrite_each_other(filled):
    assert backup.backup_now(filled) != backup.backup_now(filled)


def test_daily_backup_happens_once_a_day(filled, today):
    first = backup.daily_backup(filled, today)
    assert first.name == "2030-01-10.db"
    assert backup.daily_backup(filled, today) is None
    assert backup.daily_backup(filled, today + timedelta(days=1)).name == "2030-01-11.db"


def test_only_the_last_14_daily_backups_are_kept(filled):
    for n in range(16):
        backup.daily_backup(filled, date(2030, 1, 1) + timedelta(days=n))
    kept = sorted(p.name for p in (filled.backup_dir / "daily").iterdir())
    assert len(kept) == 14
    assert kept[0] == "2030-01-03.db"


def test_pruning_leaves_other_files_alone(filled):
    folder = filled.backup_dir / "daily"
    folder.mkdir(parents=True)
    (folder / "0000-mine.txt").write_text("keep")
    for n in range(16):
        backup.daily_backup(filled, date(2030, 1, 1) + timedelta(days=n))
    assert (folder / "0000-mine.txt").exists()


def test_backups_are_also_copied_to_the_second_folder(filled, today, tmp_path):
    second = tmp_path / "usb"
    second.mkdir()
    backup.set_second_folder(filled, str(second), date(2030, 1, 1))
    daily = backup.daily_backup(filled, today)
    now = backup.backup_now(filled)
    assert (second / "daily" / daily.name).read_bytes() == daily.read_bytes()
    assert (second / "manual" / now.name).read_bytes() == now.read_bytes()
    assert backup.warning(filled) is None


def test_a_missing_second_folder_is_a_warning_and_keeps_the_first_copy(filled, today, tmp_path):
    second = tmp_path / "usb"
    second.mkdir()
    backup.set_second_folder(filled, str(second), date(2030, 1, 1))
    shutil.rmtree(second)
    assert backup.daily_backup(filled, today).exists()
    assert "usb" in backup.warning(filled)
    second.mkdir()
    backup.backup_now(filled)
    assert backup.warning(filled) is None


def test_the_second_folder_must_be_real_and_somewhere_else(filled, tmp_path):
    filled.sources_dir.mkdir()
    for wrong in ["relative/folder", str(tmp_path / "nowhere"), str(filled.backup_dir.parent),
                  str(filled.sources_dir)]:
        with pytest.raises(backup.BackupError):
            backup.set_second_folder(filled, wrong, date(2030, 1, 1))


def test_a_new_second_folder_is_filled_at_once(filled, tmp_path):
    write(filled.sources_dir / "a.pdf")
    second = tmp_path / "usb"
    second.mkdir()
    backup.set_second_folder(filled, str(second), date(2030, 1, 1))
    assert (second / "daily" / "2030-01-01.db").exists()
    assert (second / "files" / "current" / "sources-private" / "a.pdf").exists()


def test_the_second_folder_can_be_cleared(filled, tmp_path):
    second = tmp_path / "usb"
    second.mkdir()
    backup.set_second_folder(filled, str(second), date(2030, 1, 1))
    backup.set_second_folder(filled, "  ", date(2030, 1, 1))
    assert backup.second_folder(filled) is None
