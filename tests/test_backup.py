import json
import zipfile
from datetime import date, timedelta

import pytest

from exam_desk import backup, db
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


def empty_target(tmp_path):
    return tmp_path / "elsewhere" / "exam_desk.db", tmp_path / "elsewhere" / "backups"


def test_a_backup_restores_into_an_empty_database(filled, tmp_path):
    made = backup.backup_now(filled)
    target, folder = empty_target(tmp_path)
    db.migrate(target, folder)
    backup.restore(made, target, folder)
    assert everything(target) == everything(filled.db_path)
    assert len(everything(target)["course"]) == 2


def test_a_backup_restores_where_no_database_exists(filled, tmp_path):
    made = backup.backup_now(filled)
    target, folder = empty_target(tmp_path)
    backup.restore(made, target, folder)
    assert everything(target) == everything(filled.db_path)


def test_a_daily_backup_restores_too(filled, today, tmp_path):
    made = backup.daily_backup(filled, today)
    target, folder = empty_target(tmp_path)
    backup.restore(made, target, folder)
    assert everything(target) == everything(filled.db_path)


def test_restore_never_writes_over_data(filled):
    made = backup.backup_now(filled)
    before = everything(filled.db_path)
    with pytest.raises(backup.BackupError, match="has data"):
        backup.restore(made, filled.db_path, filled.backup_dir)
    assert everything(filled.db_path) == before


@pytest.mark.parametrize("name", ["notes.db", "notes.zip"])
def test_restore_refuses_a_file_that_is_not_a_backup(tmp_path, name):
    wrong = tmp_path / name
    wrong.write_text("not a backup")
    target, folder = empty_target(tmp_path)
    with pytest.raises(backup.BackupError):
        backup.restore(wrong, target, folder)
    assert not target.exists()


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
    backup.set_second_folder(filled, str(second))
    daily = backup.daily_backup(filled, today)
    now = backup.backup_now(filled)
    assert (second / "daily" / daily.name).read_bytes() == daily.read_bytes()
    assert (second / "manual" / now.name).read_bytes() == now.read_bytes()
    assert backup.warning(filled) is None


def test_a_missing_second_folder_is_a_warning_and_keeps_the_first_copy(filled, today, tmp_path):
    second = tmp_path / "usb"
    second.mkdir()
    backup.set_second_folder(filled, str(second))
    second.rmdir()
    assert backup.daily_backup(filled, today).exists()
    assert "usb" in backup.warning(filled)
    second.mkdir()
    backup.backup_now(filled)
    assert backup.warning(filled) is None


def test_the_second_folder_must_be_real_and_somewhere_else(filled, tmp_path):
    for wrong in ["relative/folder", str(tmp_path / "nowhere"), str(filled.backup_dir.parent)]:
        with pytest.raises(backup.BackupError):
            backup.set_second_folder(filled, wrong)


def test_the_second_folder_can_be_cleared(filled, tmp_path):
    second = tmp_path / "usb"
    second.mkdir()
    backup.set_second_folder(filled, str(second))
    backup.set_second_folder(filled, "  ")
    assert backup.second_folder(filled) is None
