import io
import json
import re
import shutil
import zipfile
from datetime import timedelta

import pytest

from exam_desk import backup, db


def words(response):
    """The page as a reader sees it: no tags, single spaces."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", response.text))


def test_an_empty_app_says_how_to_load_a_semester(owner):
    assert "load-semester" in words(owner.get("/"))


def test_courses_show_what_is_missing(owner, example):
    page = words(owner.get("/"))
    assert "Theory of Tea" in page and "EX101T" in page
    assert "Code not known yet" in page


def test_an_unconfirmed_code_is_marked(owner, example, config):
    assert "unconfirmed" in words(owner.get("/courses/ex1-tea"))
    with db.open_db(config.db_path) as con:
        con.execute("UPDATE course SET code_confirmed = 1")
    assert "unconfirmed" not in words(owner.get("/courses/ex1-tea"))


def test_a_course_without_units_says_so(owner, example):
    assert "No unit list yet" in words(owner.get("/courses/ex1-elective"))


def test_units_count_notes_and_questions(owner, example, config):
    assert "No notes yet No questions yet" in words(owner.get("/courses/ex1-tea"))
    with db.open_db(config.db_path) as con:
        con.execute("INSERT INTO question (unit_id, body, marks) VALUES ('ex1-tea-u1', 'Q', 8)")
        con.executemany(
            "INSERT INTO note_point (unit_id, kind, position, body, file, page)"
            " VALUES ('ex1-tea-u1', 'summary', ?, 'B', 'a.pdf', '1')", [(1,), (2,)])
    for path in ("/courses/ex1-tea", "/units/ex1-tea-u1"):
        assert "2 notes 1 question" in words(owner.get(path))


def test_the_unit_page_shows_syllabus_and_topics(owner, example):
    page = words(owner.get("/units/ex1-tea-u1"))
    assert "Green, black and white tea" in page and "Kinds of leaf" in page
    empty = words(owner.get("/units/ex1-tea-u2"))
    assert "No syllabus text yet" in empty and "No topics yet" in empty


def test_past_semesters_are_listed_apart(owner, example, config):
    with db.open_db(config.db_path) as con:
        con.execute("UPDATE semester SET status = 'past'")
    page = words(owner.get("/"))
    assert "Earlier semesters" in page and "Theory of Tea" in page


@pytest.mark.parametrize("path", ["/courses/none", "/units/none", "/backup/files/none.zip",
                                  "/backup/files/..%2f..%2fexam_desk.db"])
def test_unknown_things_give_a_plain_not_found_page(owner, path):
    response = owner.get(path)
    assert response.status_code == 404
    assert "Not found" in words(response)


def test_text_from_the_file_cannot_become_html(owner, example, config):
    with db.open_db(config.db_path) as con:
        con.execute("UPDATE course SET name = '<script>x</script>'")
    assert "<script>" not in owner.get("/").text


def test_back_up_now_and_download_it(owner, example):
    assert owner.post("/backup").status_code == 303
    link = re.search(r"/backup/files/[^\"]+\.zip", owner.get("/backup").text)[0]
    data = owner.get(link).content
    assert "exam_desk.db" in zipfile.ZipFile(io.BytesIO(data)).namelist()


def test_the_json_export_can_be_downloaded(owner, example):
    response = owner.get("/backup/export.json")
    assert "attachment" in response.headers["content-disposition"]
    assert len(json.loads(response.content)["tables"]["course"]) == 2


def test_setting_the_second_folder(owner, tmp_path, config):
    second = tmp_path / "usb"
    second.mkdir()
    assert owner.post("/backup/second", data={"folder": str(second)}).status_code == 303
    assert str(second) in owner.get("/backup").text
    wrong = owner.post("/backup/second", data={"folder": "/no/such/place"})
    assert wrong.status_code == 400
    assert "There is no folder at /no/such/place" in words(wrong)
    assert backup.second_folder(config) == str(second)


def test_a_failed_second_copy_warns_on_every_page(owner, tmp_path, example):
    second = tmp_path / "usb"
    second.mkdir()
    owner.post("/backup/second", data={"folder": str(second)})
    shutil.rmtree(second)
    owner.post("/backup")
    for path in ("/", "/courses/ex1-tea", "/units/ex1-tea-u1", "/backup"):
        assert "second backup copy" in words(owner.get(path))


def test_a_backup_is_made_on_the_first_start_of_the_day(visitor, config):
    daily = config.backup_dir / "daily"
    assert [p.name for p in daily.iterdir()] == ["2030-01-10.db"]


def test_and_on_the_next_day_if_the_app_was_left_running(make_client, config, today):
    days = [today]
    client = make_client(today=lambda: days[0])
    client.post("/login", data={"access_key": "right-key"})
    days[0] += timedelta(days=1)
    client.get("/")
    assert (config.backup_dir / "daily" / "2030-01-11.db").exists()


def test_a_failed_daily_backup_warns_and_the_app_still_opens(make_client, config):
    config.backup_dir.mkdir(parents=True)
    (config.backup_dir / "daily").write_text("a file is in the way")
    client = make_client()
    client.post("/login", data={"access_key": "right-key"})
    page = client.get("/")
    assert page.status_code == 200
    assert "daily backup failed" in words(page)


def test_every_page_has_the_basics_for_phones_and_keyboards(owner, example):
    for path in ("/", "/courses/ex1-tea", "/units/ex1-tea-u1", "/backup"):
        html = owner.get(path).text
        assert '<html lang="en">' in html and 'name="viewport"' in html
        assert html.count("<h1") == 1 and '<main id="main"' in html and 'href="#main"' in html
        for field in re.findall(r'<input[^>]* id="([^"]+)"', html):
            assert f'for="{field}"' in html


def test_a_unit_can_be_switched_to_started_and_back(owner, example):
    assert "Not started" in words(owner.get("/units/ex1-tea-u1"))
    response = owner.post("/units/ex1-tea-u1/started", data={"started": "yes"})
    assert response.status_code == 303 and response.headers["location"] == "/units/ex1-tea-u1"
    assert "Not started" not in words(owner.get("/units/ex1-tea-u1"))
    course = words(owner.get("/courses/ex1-tea"))
    assert course.count("Not started") == 1 and course.count("Started") == 1
    owner.post("/units/ex1-tea-u1/started", data={"started": "no"})
    assert "Not started" in words(owner.get("/units/ex1-tea-u1"))


@pytest.mark.parametrize("path, data, status", [
    ("/units/none/started", {"started": "yes"}, 404),
    ("/units/ex1-tea-u1/started", {"started": "maybe"}, 422),
    ("/units/ex1-tea-u1/started", {}, 422),
])
def test_a_wrong_started_request_changes_nothing(owner, example, path, data, status):
    assert owner.post(path, data=data).status_code == status
    assert "Not started" in words(owner.get("/units/ex1-tea-u1"))


def test_the_backup_page_says_how_many_files_are_covered(owner, config):
    config.sources_dir.mkdir()
    (config.sources_dir / "a.pdf").write_text("x")
    owner.post("/backup")
    assert "1 file" in words(owner.get("/backup"))


def test_the_page_refuses_the_backup_of_another_install(owner, tmp_path, config):
    usb = tmp_path / "usb"
    (usb / "files" / "current" / "sources-private").mkdir(parents=True)
    (usb / "files" / "current" / "sources-private" / "old.pdf").write_text("old")
    (usb / "exam-desk-install.txt").write_text("someone-else")
    response = owner.post("/backup/second", data={"folder": str(usb)})
    assert response.status_code == 400
    assert "another install" in words(response) and "restore" in words(response)
    assert backup.second_folder(config) is None
