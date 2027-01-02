"""The Today page with the daily plan. "Today" is 10 January 2030, the first test starts on 4 February."""

import itertools
import re
from datetime import date
from pathlib import Path

import pytest
import yaml

from exam_desk import db
from exam_desk.semester import load_semester_file
from tests.conftest import EXAMPLE
from tests.test_pages import words

LEAF, DRYING = "ex1-tea-u1-t01", "ex1-tea-u1-t02"


def run(config, sql, *values):
    with db.open_db(config.db_path) as con:
        return [tuple(r) for r in con.execute(sql, values)]


FORMS = itertools.count()


def rate(owner, topic, result="solid", minutes="20", form=None):
    """Each call is a new form, unless it is given one."""
    return owner.post(f"/topics/{topic}/check", data={
        "result": result, "minutes": minutes, "form_id": form or f"form-{next(FORMS):06}"})


def scheme(owner, kind="theory", tests="2"):
    owner.post("/courses/ex1-tea/scheme/start", data={"kind": kind, "tests": tests, "maximum": "50"})


def score(owner, config, *scores):
    ids = [str(r[0]) for r in run(config, "SELECT id FROM mark_component ORDER BY position")]
    typed = list(scores) + [""] * (len(ids) - len(scores))
    assert owner.post("/courses/ex1-tea/marks", data={"id": ids, "score": typed}).status_code == 303


def test_the_plan_names_one_topic_first_and_why(owner, example):
    html = owner.get("/").text
    assert html.count('class="go"') == 1 and f'action="/topics/{LEAF}/start"' in html
    page = words(owner.get("/"))
    assert "Practise now: Theory of Tea, unit 1 Kinds of leaf" in page
    assert "Never practised" in page and "Test 1 in 25 days" in page
    assert "Then practise: Theory of Tea, unit 1 Drying" in page


def test_the_day_is_45_minutes_until_you_change_it(owner, example, config):
    assert "40 of 45 minutes planned" in words(owner.get("/"))
    assert owner.post("/plan/minutes", data={"minutes": "30"}).status_code == 303
    page = words(owner.get("/"))
    assert "20 of 30 minutes planned" in page and "No time today" in page and "Drying" in page


@pytest.mark.parametrize("minutes", ["", "5", "500", "abc", "-30"])
def test_wrong_minutes_are_refused(owner, example, config, minutes):
    assert owner.post("/plan/minutes", data={"minutes": minutes}).status_code == 422
    assert run(config, "SELECT * FROM setting WHERE key = 'daily_minutes'") == []


def test_a_rating_moves_the_plan_on(owner, example, config):
    response = rate(owner, LEAF)
    assert response.status_code == 303 and response.headers["location"] == "/?saved=1"
    assert run(config, "SELECT checked_on, result, minutes FROM topic_check") == [("2030-01-10", "solid", 20)]
    assert run(config, "SELECT started FROM unit WHERE id = 'ex1-tea-u1'") == [(1,)]
    html = owner.get("/").text
    assert f'action="/topics/{DRYING}/start"' in html
    page = words(owner.get("/"))
    assert "Done today: 1 sitting, 20 minutes" in page and "Kinds of leaf Back on 13 January" in page


def test_when_the_day_is_done_it_says_so(owner, example):
    rate(owner, LEAF, minutes="25")
    rate(owner, DRYING, "weak", minutes="25")
    page = owner.get("/")
    assert 'class="sign"' not in page.text and "Done for today" in words(page)


def test_a_wrong_rating_can_be_taken_back(owner, example, config):
    rate(owner, LEAF, "weak")
    link = re.search(r'/checks/\d+/delete', owner.get(f"/topics/{LEAF}").text)[0]
    assert owner.post(link).status_code == 303
    assert run(config, "SELECT count(*) FROM topic_check") == [(0,)]


@pytest.mark.parametrize("data", [{"result": "great", "minutes": "10"}, {"result": "solid", "minutes": "x"},
                                  {"result": "solid", "minutes": "9999"}, {}])
def test_a_wrong_rating_request_saves_nothing(owner, example, config, data):
    assert owner.post(f"/topics/{LEAF}/check", data={"form_id": "form-abc", **data}).status_code == 422
    assert run(config, "SELECT count(*) FROM topic_check") == [(0,)]


def test_a_double_tap_saves_one_rating(owner, example, config):
    form = re.search(r'name="form_id" value="([^"]+)"', owner.get(f"/topics/{LEAF}").text)[1]
    first, second = rate(owner, LEAF, form=form), rate(owner, LEAF, form=form)
    assert first.headers["location"] == second.headers["location"] == "/?saved=1"
    assert run(config, "SELECT result, minutes FROM topic_check") == [("solid", 20)]
    page = words(owner.get("/"))
    assert "Done today: 1 sitting, 20 minutes" in page and "Back on 13 January" in page


def test_the_same_form_with_another_answer_corrects_it(owner, example, config):
    rate(owner, LEAF, "solid", form="form-abc")
    rate(owner, LEAF, "weak", form="form-abc")
    assert run(config, "SELECT result FROM topic_check") == [("weak",)]


def test_a_rating_without_a_form_id_is_refused(owner, example, config):
    response = owner.post(f"/topics/{LEAF}/check", data={"result": "solid", "minutes": "5"})
    assert response.status_code == 422 and run(config, "SELECT * FROM topic_check") == []


def test_two_sittings_on_one_day_are_one_step_but_both_count_as_time(owner, example):
    rate(owner, LEAF, minutes="10")
    rate(owner, LEAF, minutes="15")
    page = words(owner.get("/"))
    assert "25 minutes" in page and "Kinds of leaf Back on 13 January" in page


def test_ratings_of_earlier_days_can_be_taken_back(owner, example, config):
    with db.open_db(config.db_path) as con:
        con.execute("INSERT INTO topic_check (topic_id, checked_on, result, minutes)"
                    " VALUES (?, '2030-01-04', 'solid', 9)", (LEAF,))
    assert "/checks/1/delete" in owner.get(f"/topics/{LEAF}").text
    assert owner.post("/checks/1/delete").status_code == 303
    assert run(config, "SELECT * FROM topic_check") == []


def test_unknown_topics_and_tests_are_not_found(owner, example):
    for path in ("/topics/none", "/tests/none"):
        assert owner.get(path).status_code == 404
    assert rate(owner, "none").status_code == 404


def test_the_topic_page_says_what_to_do_and_what_the_ratings_mean(owner, example):
    page = words(owner.get(f"/topics/{LEAF}"))
    assert "Kinds of leaf" in page and "Weak" in page and "Shaky" in page and "Solid" in page
    assert "No files for this unit yet" in page


def test_the_topic_page_shows_its_marks(owner, example, config):
    assert "a guess without a marking scheme" in words(owner.get(f"/topics/{LEAF}"))
    scheme(owner)
    page = words(owner.get(f"/topics/{LEAF}"))
    assert "Worth about 12.5 marks in Test 1. Aim for 46 of 50 in Unit test 1. You can still lose 9 marks" in page
    score(owner, config, "20")
    assert "O is not possible, the best left is A+" in words(owner.get(f"/topics/{LEAF}"))


# --- What a test covers

def test_setting_what_a_test_covers_changes_the_plan(owner, example, config):
    assert "not set" in words(owner.get("/"))
    response = owner.post("/tests/ex1-test1", data={"units": ["ex1-tea-u2"], "day-ex1-tea": "2030-02-06"})
    assert response.status_code == 303
    assert run(config, "SELECT course_id, held_on FROM exam") == [("ex1-tea", "2030-02-06")]
    page = owner.get("/")
    assert 'class="sign"' not in page.text  # unit 2 has no topics
    assert "Unit 1: not in Test 1" in words(page)
    html = owner.get("/tests/ex1-test1").text
    assert re.search(r'value="ex1-tea-u2"[^>]* checked', html) and "2030-02-06" in html


@pytest.mark.parametrize("data", [{"units": ["ex1-tea-u9"]}, {"day-ex1-tea": "soon"}])
def test_a_wrong_test_form_saves_nothing(owner, example, config, data):
    assert owner.post("/tests/ex1-test1", data=data).status_code in (400, 409)
    assert run(config, "SELECT count(*) FROM exam") == [(0,)]


# --- Time

def test_it_says_early_when_the_time_is_not_enough(owner, example, config):
    with db.open_db(config.db_path) as con:
        con.executemany("INSERT INTO topic (id, unit_id, position, title) VALUES (?, 'ex1-tea-u1', ?, 'T')",
                        [(f"more-{n}", n) for n in range(10, 60)])
    page = words(owner.get("/"))
    assert "Not enough time for Test 1" in page and "95 minutes a day" in page
    assert "Enough time" not in page


def test_it_says_when_the_time_is_enough(owner, example):
    assert "Enough time for Test 1" in words(owner.get("/"))


# --- After an exam

def test_each_test_has_a_target(owner, example):
    scheme(owner)
    assert "Aim for 46 of 50 in Unit test 1" in words(owner.get("/"))
    assert "aim for 46" in words(owner.get("/courses/ex1-tea/marks"))


def test_marks_below_the_target_are_named_and_the_next_target_moves(owner, example, config):
    scheme(owner)
    owner.post("/tests/ex1-test1", data={"units": ["ex1-tea-u1"]})
    rate(owner, LEAF)
    assert f'href="/topics/{LEAF}"><' not in owner.get("/").text
    score(owner, config, "42")
    page = words(owner.get("/"))
    assert "Unit test 1: 42 of 50. The target was 46, so you are 4 below." in page
    assert "Aim for 47 of 50 in Unit test 2" in page
    assert "The target was 46" in words(owner.get("/courses/ex1-tea/marks"))


def test_a_solid_topic_is_shaky_again_after_a_test_below_target(owner, example, config):
    scheme(owner)
    owner.post("/tests/ex1-test1", data={"units": ["ex1-tea-u1"]})
    rate(owner, LEAF)
    score(owner, config, "30")
    assert "Shaky" in words(owner.get("/units/ex1-tea-u1"))


def test_marks_on_target_are_named_too(owner, example, config):
    scheme(owner)
    score(owner, config, "47")
    assert "The target was 46, reached." in words(owner.get("/"))


def test_it_says_at_once_when_o_is_gone(owner, example, config):
    scheme(owner)
    score(owner, config, "20")
    page = words(owner.get("/"))
    assert "O is not possible" in page and "A+" in page


def test_it_asks_for_marks_when_a_test_is_over(make_client, config, example):
    client = make_client(today=lambda: date(2030, 2, 10))
    client.post("/login", data={"access_key": "right-key"})
    scheme(client)
    assert "Test 1 is over. Enter your mark" in words(client.get("/"))
    score(client, config, "45")
    assert "is over. Enter your mark" not in words(client.get("/"))


# --- A new semester needs only a file

def test_a_second_semester_needs_only_its_file(owner, example, config, tmp_path):
    data = yaml.safe_load(
        Path(EXAMPLE).read_text(encoding="utf8").replace("ex1-", "ex2-").replace("id: ex1", "id: ex2"))
    data["semester"].update(number=2, name="Second Semester")
    tea = data["courses"][0]
    tea.update(name="Theory of Coffee", scheme={"kind": "project", "tests": 2, "maximum": 25})
    tea["tests"] = [{"window": "ex2-test1", "units": [1], "date": date(2030, 2, 5)}]
    path = tmp_path / "second.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf8")
    with db.open_db(config.db_path) as con:
        con.execute("UPDATE semester SET status = 'past'")
        load_semester_file(con, path)
    page = words(owner.get("/"))
    assert "Practise now: Theory of Coffee, unit 1" in page and "Test 1 in 26 days" in page
    assert "Aim for 23 of 25 in Unit test 1" in page and "Theory of Tea" not in page


# --- The grid on the Courses page shows how well each unit sits

def cell(owner, unit="ex1-tea-u1"):
    html = owner.get("/courses").text
    return re.search(rf'<a class="cell[^>]*href="/units/{unit}".*?</a>', html, re.S)[0]


def test_the_grid_counts_the_ratings_of_each_unit(owner, example, config):
    assert "solid" not in cell(owner) and "Not started" in cell(owner)
    rate(owner, LEAF)
    rate(owner, DRYING, "weak")
    assert "1 of 2 solid (0 tested), 1 weak" in re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", cell(owner)))
    assert [cell(owner).count(f'class="{s}"') for s in ("solid", "shaky", "weak", "new")] == [1, 0, 1, 0]
    assert "solid" not in cell(owner, "ex1-tea-u2")


def test_the_grid_shows_topics_not_practised_yet(owner, example):
    rate(owner, LEAF, "shaky")
    assert [cell(owner).count(f'class="{s}"') for s in ("solid", "shaky", "weak", "new")] == [0, 1, 0, 1]


def test_the_grid_agrees_with_the_plan_after_a_test_below_target(owner, example, config):
    scheme(owner)
    owner.post("/tests/ex1-test1", data={"units": ["ex1-tea-u1"]})
    rate(owner, LEAF)
    score(owner, config, "30")
    assert "0 of 2 solid, 1 shaky" in re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", cell(owner)))


# --- The folded corner: the working behind the first task

def test_the_corner_shows_the_working_of_the_first_task(owner, example):
    scheme(owner)
    html = owner.get("/").text
    back = words(type("R", (), {"text": re.search(r'<details class="corner">.*?</details>', html, re.S)[0]}))
    assert "Why this one?" in back and "Kinds of leaf" in back
    # 25 marks shared by 2 topics, never practised, 25 days left: 12.5 x 1 x 1 / 1 / 25.
    assert "12.5 × 1 × 1 ÷ 1 ÷ 25 = 0.5" in back
    assert "Drying" in back  # the runner-up


def test_no_corner_without_a_task(owner, example, config):
    with db.open_db(config.db_path) as con:
        con.execute("DELETE FROM topic")
    assert 'class="corner"' not in owner.get("/").text


def test_the_gauge_fills_with_the_minutes_done_today(owner, example):
    assert 'aria-label="0 of 45 minutes done today"' in owner.get("/").text
    rate(owner, LEAF, minutes="18")
    html = owner.get("/").text
    assert 'aria-label="18 of 45 minutes done today"' in html and "height:40%" in html
    rate(owner, DRYING, minutes="60")
    assert "height:100%" in owner.get("/").text  # never more than full
