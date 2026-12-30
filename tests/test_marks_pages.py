import re

import pytest

from exam_desk import db
from tests.test_pages import words

COURSE = "/courses/ex1-tea/marks"
SCHEME = "/courses/ex1-tea/scheme"


@pytest.fixture
def started(owner, example):
    """The example course with the theory scheme and two unit tests."""
    response = owner.post(SCHEME + "/start", data={"kind": "theory", "tests": "2", "maximum": "50"})
    assert response.status_code == 303 and response.headers["location"] == COURSE
    return owner


def parts(config):
    with db.open_db(config.db_path) as con:
        return [dict(r) for r in con.execute("SELECT * FROM mark_component ORDER BY position")]


def scores(config, *values):
    return {"id": [str(p["id"]) for p in parts(config)], "score": list(values)}


def scheme(config, source="", **changes):
    """The scheme form as the browser would send it, plus one empty row."""
    rows = parts(config)
    data = {"id": [str(p["id"]) for p in rows] + [""], "name": [p["name"] for p in rows] + [""],
            "part": [p["part"] for p in rows] + ["internal"],
            "weight": [p["weight"] for p in rows] + [""],
            "maximum": [p["maximum"] for p in rows] + [""], "source": source}
    data.update(changes)
    return data


def test_a_course_without_a_scheme_says_so(owner, example):
    assert "No marking scheme yet" in words(owner.get(COURSE))
    assert "No marking scheme yet" in words(owner.get("/marks"))


def test_a_new_scheme_is_unconfirmed_and_needs_59(started):
    page = words(started.get(COURSE))
    assert "Scheme unconfirmed" in page
    assert "Paper mark for O: 59 out of 75" in page
    assert "if you score everything still left" in page
    assert "Lost 0" in page and "Internals still possible 60 of 60" in page
    assert "unpublished" in page


def test_entering_scores(started, config, today):
    response = started.post(COURSE, data=scores(config, "46", "", "10", ""))
    assert response.status_code == 303
    page = words(started.get(COURSE))
    assert "Earned 33" in page and "Lost 2" in page and "Internals still possible 58 of 60" in page
    assert "Paper mark for O: 62 out of 75" in page
    assert [p["score"] for p in parts(config)] == ["46", None, "10", None]
    assert parts(config)[0]["scored_on"] == today.isoformat()
    assert parts(config)[1]["scored_on"] is None


def test_when_o_is_gone_the_next_grade_is_shown(started, config):
    started.post(COURSE, data=scores(config, "26", "", "", ""))
    for path in (COURSE, "/marks"):
        page = words(started.get(path))
        assert "O is not possible" in page and "A+" in page and "62" in page


def test_a_score_can_be_cleared(started, config):
    started.post(COURSE, data=scores(config, "26", "", "", ""))
    started.post(COURSE, data=scores(config, "", "", "", ""))
    assert parts(config)[0]["score"] is None and parts(config)[0]["scored_on"] is None


@pytest.mark.parametrize("wrong", ["51", "-1", "abc", "4,5"])
def test_a_wrong_score_saves_nothing_and_keeps_what_you_typed(started, config, wrong):
    response = started.post(COURSE, data=scores(config, wrong, "40", "", ""))
    assert response.status_code == 400
    assert "Unit test 1" in words(response) and f'value="{wrong}"' in response.text
    assert 'value="40"' in response.text and 'aria-invalid="true"' in response.text
    assert response.text.count(" autofocus") == 1  # the browser jumps to the field
    assert all(p["score"] is None for p in parts(config))


def test_a_finished_course_shows_total_and_grade(started, config):
    started.post(COURSE, data=scores(config, "50", "50", "10", "60"))
    page = words(started.get(COURSE))
    assert "Total 92 of 100" in page and "Grade O" in page and "unpublished" in page


def test_a_project_course_shows_the_highest_total(owner, example, config):
    owner.post(SCHEME + "/start", data={"kind": "project", "tests": "1", "maximum": "20"})
    owner.post(COURSE, data=scores(config, "17", "", ""))
    page = words(owner.get(COURSE))
    assert "Highest total still possible: 97 of 100" in page and "Paper mark" not in page
    assert "97" in words(owner.get("/marks"))


def test_giving_a_source_confirms_the_scheme(started, config):
    started.post(SCHEME, data=scheme(config, source="Course plan, page 3"))
    page = words(started.get(COURSE))
    assert "unconfirmed" not in page and "Course plan, page 3" in page
    started.post(SCHEME, data=scheme(config, source=""))
    assert "Scheme unconfirmed" in words(started.get(COURSE))


def test_editing_the_scheme_keeps_scores(started, config):
    started.post(COURSE, data=scores(config, "46", "", "", ""))
    data = scheme(config)
    data["name"][0], data["name"][-1] = "FT-I", "Seminar"
    data["weight"][2], data["weight"][-1] = "5", "5"
    data["maximum"][-1] = "5"
    assert started.post(SCHEME, data=data).status_code == 303
    rows = parts(config)
    assert [(r["name"], r["score"]) for r in rows] == [
        ("FT-I", "46"), ("Unit test 2", None), ("CLA-2", None), ("Semester paper", None),
        ("Seminar", None)]
    assert "Paper mark for O" in words(started.get(COURSE))


def test_clearing_a_name_removes_the_part(started, config):
    data = scheme(config)
    data["name"][1] = ""
    data["weight"][0] = "50"
    started.post(SCHEME, data=data)
    assert [r["name"] for r in parts(config)] == ["Unit test 1", "CLA-2", "Semester paper"]


def change(field, row, value):
    def apply(data):
        data[field][row] = value
    return apply


@pytest.mark.parametrize("damage, message", [
    (change("name", 0, ""), "has a score"),
    (change("maximum", 0, "40"), "above the new maximum"),
    (change("weight", 0, "0"), "weight"),
    (change("weight", 0, "lots"), "weight"),
    (change("maximum", 0, "0"), "maximum"),
    (change("part", 0, "paper"), "one semester paper"),
    (change("part", 0, "homework"), "internal or paper"),
    (change("name", 1, "Unit test 1"), "two parts"),
])
def test_a_wrong_scheme_changes_nothing(started, config, damage, message):
    started.post(COURSE, data=scores(config, "46", "", "", ""))
    before = parts(config)
    data = scheme(config)
    damage(data)
    response = started.post(SCHEME, data=data)
    assert response.status_code == 400 and message in words(response)
    assert parts(config) == before


def test_weights_that_miss_100_are_saved_but_give_no_paper_mark(started, config):
    data = scheme(config)
    data["weight"][0] = "20"
    assert started.post(SCHEME, data=data).status_code == 303
    page = words(started.get(COURSE))
    assert "add up to 95" in page and "Paper mark for" not in page


def test_a_scheme_cannot_be_started_twice(started, config):
    before = parts(config)
    response = started.post(SCHEME + "/start", data={"kind": "project", "tests": "1", "maximum": "50"})
    assert response.status_code == 400
    assert parts(config) == before


def test_attendance(started):
    url = "/courses/ex1-tea/attendance"
    assert "No attendance entered yet" in words(started.get(COURSE))
    started.post(url, data={"held": "40", "attended": "29"})
    page = words(started.get(COURSE))
    assert "72.5%" in page and "below 75%" in page
    started.post(url, data={"held": "40", "attended": "30"})
    assert "below 75%" not in words(started.get(COURSE))
    for held, attended in (("10", "11"), ("10", ""), ("x", "1"), ("-1", "-1")):
        assert started.post(url, data={"held": held, "attended": attended}).status_code == 400
    assert "30 of 40" in words(started.get(COURSE))
    started.post(url, data={"held": "", "attended": ""})
    assert "No attendance entered yet" in words(started.get(COURSE))


def test_loading_the_semester_again_keeps_marks(started, config):
    from exam_desk.semester import load_semester_file
    from tests.conftest import EXAMPLE

    started.post(COURSE, data=scores(config, "46", "", "", ""))
    started.post("/courses/ex1-tea/attendance", data={"held": "40", "attended": "30"})
    with db.open_db(config.db_path) as con:
        load_semester_file(con, EXAMPLE)
    page = words(started.get(COURSE))
    assert "Lost 2" in page and "30 of 40" in page


def test_earlier_semesters_and_cgpa(owner):
    url = "/marks/semesters"
    assert "No earlier semesters yet" in words(owner.get("/marks"))
    owner.post(url, data={"number": "1", "sgpa": "9.00", "credits": "20"})
    owner.post(url, data={"number": "2", "sgpa": "7.5", "credits": "10"})
    assert "CGPA 8.50" in words(owner.get("/marks"))
    owner.post(url, data={"number": "2", "sgpa": "9", "credits": "10"})  # corrects it
    page = words(owner.get("/marks"))
    assert "CGPA 9.00" in page and page.count("Semester 2") == 1
    owner.post(url + "/2/delete")
    assert "Semester 2" not in words(owner.get("/marks"))


@pytest.mark.parametrize("data", [
    {"number": "0", "sgpa": "9", "credits": "20"}, {"number": "1", "sgpa": "10.01", "credits": "20"},
    {"number": "1", "sgpa": "9.123", "credits": "20"}, {"number": "1", "sgpa": "9", "credits": "0"},
    {"number": "x", "sgpa": "9", "credits": "20"}, {}])
def test_a_wrong_earlier_semester_is_refused(owner, data):
    response = owner.post("/marks/semesters", data=data)
    assert response.status_code == 400 and "No earlier semesters yet" in words(response)


def test_grade_marks_come_with_their_source_and_can_be_edited(started):
    page = started.get("/marks/grades")
    assert re.findall(r'name="lowest"[^>]*value="(\d+)"', page.text) == [
        "91", "81", "71", "61", "56", "50"]
    assert "R 8.1" in page.text and "unofficial" not in page.text.lower()
    data = {"letter": ["O", "A+", "A", "B+", "B", "C"], "source": "New rules",
            "lowest": ["90", "80", "70", "60", "55", "50"]}
    assert started.post("/marks/grades", data=data).status_code == 303
    assert "Paper mark for O: 57 out of 75" in words(started.get(COURSE))
    data["lowest"][0] = "80"  # not above A+
    assert started.post("/marks/grades", data=data).status_code == 400
    data["lowest"][0], data["source"] = "90", ""
    assert started.post("/marks/grades", data=data).status_code == 400


@pytest.mark.parametrize("path", ["/courses/none/marks", "/courses/none/scheme"])
def test_unknown_courses_are_not_found(owner, path):
    assert owner.get(path).status_code == 404


@pytest.mark.parametrize("path", ["/courses/none/marks", "/courses/none/scheme",
                                  "/courses/none/scheme/start", "/courses/none/attendance"])
def test_nothing_is_saved_for_unknown_courses(owner, path):
    data = {"kind": "theory", "tests": "2", "maximum": "50", "held": "1", "attended": "1"}
    assert owner.post(path, data=data).status_code == 404


def test_the_pages_have_the_basics_for_phones_and_keyboards(started):
    for path in ("/marks", COURSE, SCHEME, "/marks/grades"):
        html = started.get(path).text
        assert html.count("<h1") == 1 and 'href="/marks"' in html
        ids = re.findall(r'<(?:input|select)[^>]* id="([^"]+)"', html)
        assert ids and len(ids) == len(set(ids))
        for field in ids:
            assert f'for="{field}"' in html
        # Every visible field has an id, so every one has a label.
        fields = re.findall(r"<(?:input|select)[^>]*>", html)
        assert all(' id="' in f or 'type="hidden"' in f for f in fields)


def test_the_course_page_links_to_its_marks(owner, example):
    assert f'href="{COURSE}"' in owner.get("/courses/ex1-tea").text


@pytest.mark.parametrize("ids", [["999", None, None, None, ""], [None, None, None, ""],
                                 ["same as 1", None, None, None, ""]])
def test_a_scheme_form_from_an_outdated_tab_is_refused_in_plain_words(started, config, ids):
    before = parts(config)
    data = scheme(config)
    if len(ids) == 4:  # one part was added in another tab
        data = {k: v if k == "source" else v[1:] for k, v in data.items()}
    elif ids[0] == "999":
        data["id"][0] = "999"
    else:
        data["id"][0] = data["id"][1]
    response = started.post(SCHEME, data=data)
    assert response.status_code == 409 and "out of date" in words(response)
    assert parts(config) == before


def test_scores_from_an_outdated_tab_are_refused_in_plain_words(started, config):
    data = scores(config, "10", "", "", "")
    data["id"].reverse()
    response = started.post(COURSE, data=data)
    assert response.status_code == 409 and "Nothing was saved" in words(response)
    assert all(p["score"] is None for p in parts(config))
