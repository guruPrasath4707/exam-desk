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
    page = words(owner.get("/courses"))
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
    for path in ("/", "/courses", "/courses/ex1-tea", "/units/ex1-tea-u1", "/marks", "/backup"):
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


# --- The home page at a glance. "Today" is 10 January 2030 in these tests.

def test_home_counts_the_days_to_the_next_test(owner, example):
    page = words(owner.get("/"))
    assert "25 days to Test 1" in page and "4 February" in page and "unconfirmed" in page


def test_home_without_test_dates_says_so(owner, example, config):
    with db.open_db(config.db_path) as con:
        con.execute("DELETE FROM test_window")
    page = words(owner.get("/"))
    assert "No test dates yet" in page and "days to" not in page


@pytest.mark.parametrize("starts, ends, text", [
    ("2030-01-11", None, "1 day to Test 1"), ("2030-01-10", "2030-01-12", "Test 1 is on now"),
    ("2030-01-01", "2030-01-05", "No tests left")])
def test_home_countdown_wording(owner, example, config, starts, ends, text):
    with db.open_db(config.db_path) as con:
        con.execute("DELETE FROM test_window WHERE id = 'ex1-final'")
        con.execute("UPDATE test_window SET starts_on = ?, ends_on = ?", (starts, ends))
    assert text in words(owner.get("/"))


def test_home_has_one_study_next_action_with_its_reason(owner, example):
    html = owner.get("/").text
    assert html.count('class="sign"') == 1
    sign = re.search(r'<a class="sign" href="([^"]+)".*?</a>', html, re.S)
    assert sign[1] == "/units/ex1-tea-u1"
    text = re.sub(r"<[^>]+>|\s+", " ", sign[0])
    assert "Leaves" in text and "Theory of Tea" in text and "4-credit" in text


def test_study_next_moves_on_and_ends(owner, example):
    owner.post("/units/ex1-tea-u1/started", data={"started": "yes"})
    assert 'class="sign" href="/units/ex1-tea-u2"' in owner.get("/").text
    owner.post("/units/ex1-tea-u2/started", data={"started": "yes"})
    page = owner.get("/")
    assert 'class="sign"' not in page.text and "Every listed unit is started" in words(page)


def test_home_lists_the_test_dates_and_marks_the_next_one(owner, example):
    html = owner.get("/").text
    strip = re.search(r'<ul class="dates">.*?</ul>', html, re.S)[0]
    assert [re.sub(r"<[^>]+>|\s+", " ", x).split() for x in re.findall(r"<li.*?</li>", strip, re.S)] == [
        ["Test", "1", "4", "Feb", "to", "8", "Feb", "Next"], ["Final", "exams", "from", "6", "May"]]


def test_home_shows_what_comes_after_the_first_unit(owner, example, config):
    assert "Then:" not in words(owner.get("/"))  # only one course has units
    with db.open_db(config.db_path) as con:
        con.execute("INSERT INTO unit (id, course_id, number, title) VALUES ('ex1-e-u1', 'ex1-elective', 1, 'Cups')")
    page = owner.get("/")
    assert "Then: Elective, unit 1 Cups" in words(page) and 'href="/units/ex1-e-u1"' in page.text


def test_home_shows_the_topics_of_the_unit_to_study(owner, example):
    page = words(owner.get("/"))
    assert "Kinds of leaf" in page and "Drying" in page


def test_courses_page_shows_every_unit_of_every_course(owner, example):
    page = owner.get("/courses")
    grid = re.search(r"<table class=\"grid\".*?</table>", page.text, re.S)[0]
    assert grid.count('href="/units/') == 2 and grid.count("Not started") == 2
    assert "Theory of Tea" in grid and "Leaves" in grid and "No unit list yet" in grid
    owner.post("/units/ex1-tea-u1/started", data={"started": "yes"})
    grid = re.search(r"<table class=\"grid\".*?</table>", owner.get("/courses").text, re.S)[0]
    assert grid.count("Not started") == 1 and grid.count("Started") == 1


def test_courses_page_shows_a_unit_number_that_a_course_does_not_have_as_empty(owner, example, config):
    """Units are placed by their number, not by counting."""
    with db.open_db(config.db_path) as con:
        con.execute("UPDATE unit SET number = 3 WHERE id = 'ex1-tea-u2'")
    grid = re.search(r"<tbody>.*?</tbody>", owner.get("/courses").text, re.S)[0]
    row = re.search(r"<tr.*?</tr>", grid, re.S)[0]
    cells = re.findall(r"<td.*?</td>", row, re.S)
    assert len(cells) == 3 and "/units/" not in cells[1] and "ex1-tea-u2" in cells[2]


def test_courses_page_without_a_semester(owner):
    assert "No current semester is loaded" in words(owner.get("/courses"))


def test_the_menu_says_where_you_are(owner, example):
    for path, name in (("/", "Today"), ("/courses", "Courses"), ("/courses/ex1-tea", "Courses"),
                       ("/units/ex1-tea-u1", "Courses"), ("/marks", "Marks"),
                       ("/courses/ex1-tea/marks", "Marks"), ("/backup", "Backup")):
        assert re.findall(r'aria-current="page">([^<]+)<', owner.get(path).text) == [name], path


def test_courses_page_shows_progress_and_what_is_not_counted(owner, example):
    owner.post("/units/ex1-tea-u1/started", data={"started": "yes"})
    assert "1 of 2 units started" in words(owner.get("/"))
    page = words(owner.get("/courses"))
    assert "50% of the semester started" in page
    assert "3 credits have no unit list yet" in page


def test_home_shows_marks_per_course(owner, example):
    assert "No marking scheme yet" in words(owner.get("/"))
    owner.post("/courses/ex1-tea/scheme/start", data={"kind": "theory", "tests": "2", "maximum": "50"})
    page = words(owner.get("/"))
    assert "59 of 75 for O" in page and "Earned 0" in page and "Lost 0" in page


def test_course_page_shows_topic_counts_and_marks(owner, example):
    page = words(owner.get("/courses/ex1-tea"))
    assert "2 topics" in page and "No topics yet" in page and "No marking scheme yet" in page
    owner.post("/courses/ex1-tea/scheme/start", data={"kind": "theory", "tests": "2", "maximum": "50"})
    assert "59 of 75" in words(owner.get("/courses/ex1-tea"))


def test_course_page_offers_to_start_only_the_next_unit(owner, example):
    html = owner.get("/courses/ex1-tea").text
    assert html.count("Start this unit") == 1 and 'action="/units/ex1-tea-u1/started"' in html


def test_marks_page_draws_a_bar_and_the_o_line(owner, example):
    assert 'class="tank"' not in owner.get("/marks").text
    owner.post("/courses/ex1-tea/scheme/start", data={"kind": "theory", "tests": "2", "maximum": "50"})
    html = owner.get("/marks").text
    assert "Earned 0, still reachable 100, lost 0" in html
    assert "bottom:91%" in html and "O 91" in html


def test_fonts_and_styles_are_ours_and_kept_by_the_browser(owner, visitor):
    html = owner.get("/").text
    assert "http://" not in html and "https://" not in html
    font = re.search(r'href="(/static/[^"]+\.woff2)"', html)[1]
    response = owner.get(font)
    assert response.status_code == 200 and "max-age" in response.headers["cache-control"]
    assert owner.get("/static/style.css").headers["cache-control"] == "no-cache"
    assert "<script" not in html


def test_the_login_page_asks_for_nothing_that_needs_a_login(visitor):
    html = visitor.get("/login").text
    assert "/static/" not in html and not re.search(r"url\((?!#)|@import", html)
