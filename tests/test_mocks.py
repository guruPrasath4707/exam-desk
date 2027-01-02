"""Timed mocks. The clock starts at 18:00 on 10 January 2030."""

from datetime import timedelta
from fractions import Fraction as F

import pytest

from exam_desk import mock
from tests.test_pages import words
from tests.test_questions import UNIT, save
from tests.test_sitting import clock, desk  # noqa: F401
from tests.test_today import DRYING, LEAF, run, scheme

PATTERN = {"name": "FT-I", "minutes": "60", "source": "Class test 2029", "part": ["Part A", "Part B"],
           "asked": ["2", "3"], "counted": ["", "2"], "each": ["4", "8"]}


def question(text, marks, topic=DRYING, kind="problem"):
    return (f"## Question\nunit: {UNIT}\ntopic: {topic}\ntype: {kind}\nmarks: {marks}\n\n{text}\n\n"
            f"### Answer\nSecret of {text}\n\n### Key points\n- Point of {text}\n\n")


BANK = (question("A one", 4, LEAF) + question("A two", 4) + question("B one", 8, LEAF) + question("B two", 8)
        + question("B three", 8, LEAF))


@pytest.fixture
def ready_desk(desk):  # noqa: F811
    save(desk, BANK)
    assert desk.post("/mocks/patterns", data=PATTERN).status_code == 303
    return desk


def begin(client, form="form-abc", units=(UNIT,)):
    return client.post("/mocks/start", data={"pattern": "1", "course": "ex1-tea", "units": list(units), "form_id": form})


def mark(client, *scores, mock_id=1, reasons="forgot a step"):
    """scores by position; None is not answered"""
    data = {}
    for n, got in enumerate(scores, 1):
        data[f"score-{n}"] = "" if got is None else str(got)
        data[f"reason-{n}"] = reasons if got is not None else ""
    return client.post(f"/mocks/{mock_id}/mark", data=data)


# --- The sums

def test_a_mock_spreads_over_topics_and_never_repeats():
    parts = [mock.Part("A", 2, 2, 4), mock.Part("B", 1, 1, 4)]
    bank = [mock.Candidate(1, 4, "x"), mock.Candidate(2, 4, "x"), mock.Candidate(3, 4, "y"), mock.Candidate(4, 8, "y")]
    chosen, lacking = mock.build(parts, bank)
    assert [q.id for _, q in chosen] == [1, 3, 2] and lacking == []


def test_what_is_missing_is_counted_per_part():
    _, lacking = mock.build([mock.Part("A", 3, 3, 4), mock.Part("B", 1, 1, 8)], [mock.Candidate(1, 4, None)])
    assert [(l.part.name, l.found) for l in lacking] == [("A", 1), ("B", 0)]


def marked(*rows, counted=2):
    return [mock.Marked("B", counted, 8, topic, None if got is None else F(got), reason) for got, topic, reason in rows]


def test_lost_marks_by_reason_with_what_was_not_answered():
    rows = marked((6, "x", "misread"), (None, "y", None), (None, "z", None))
    assert mock.lost_by_reason(rows) == [("not answered", 8), ("misread", 2)]
    assert mock.score(rows) == 6


def test_topics_come_weakest_first_with_one_rating_each():
    rows = marked((8, "x", None), (2, "y", "misread"), (4, "y", "misread"), counted=3)
    assert mock.by_topic(rows) == [("y", 6, 16), ("x", 8, 8)]
    assert [mock.rate(F(g), p) for g, p in ((8, 8), (8, 16), (7, 16))] == ["solid", "shaky", "weak"]


# --- Patterns

@pytest.mark.parametrize("change, problem", [
    ({"source": ""}, "Which real paper"), ({"name": ""}, "name"), ({"minutes": "x"}, "minutes"),
    ({"asked": ["2", "x"]}, "questions"), ({"counted": ["", "4"]}, "to answer"), ({"each": ["", "8"]}, "marks"),
    ({"part": ["", ""], "asked": ["", ""], "counted": ["", ""], "each": ["", ""]}, "at least one part"),
    ({"part": ["A", "A"]}, "its own name")])
def test_a_wrong_pattern_is_not_saved(desk, config, change, problem):  # noqa: F811
    response = desk.post("/mocks/patterns", data={**PATTERN, **change})
    assert response.status_code == 400 and problem in words(response)
    assert run(config, "SELECT * FROM pattern") == []


def test_the_app_ships_without_a_pattern(desk):  # noqa: F811
    assert "No pattern yet" in words(desk.get("/mocks")) and "does not guess" in words(desk.get("/mocks"))


# --- Starting

def test_too_few_questions_say_how_many_and_start_nothing(desk, config):  # noqa: F811
    desk.post("/mocks/patterns", data=PATTERN)
    save(desk, question("A one", 4) + question("B one", 8) + question("pick", 8, kind="mcq"))
    page = words(desk.get("/mocks/new?pattern=1&course=ex1-tea&unit=" + UNIT))
    assert "Part A needs 2 questions for 4 marks. 1 is missing." in page
    assert "Part B needs 3 questions for 8 marks. 2 are missing." in page
    assert "1 multiple-choice question is left out" in page
    assert begin(desk).status_code == 400 and run(config, "SELECT * FROM mock") == []


def test_units_start_as_the_next_test_covers_them(ready_desk):
    ready_desk.post("/tests/ex1-test1", data={"units": [UNIT]})
    html = ready_desk.get("/mocks/new?pattern=1&course=ex1-tea").text
    assert f'value="{UNIT}" checked' in html and "Every part has enough questions" in words(ready_desk.get("/mocks/new?pattern=1&course=ex1-tea"))


def test_a_double_tap_starts_one_mock(ready_desk, config):
    assert begin(ready_desk).headers["location"] == begin(ready_desk).headers["location"] == "/mocks/1"
    assert run(config, "SELECT count(*) FROM mock") == [(1,)]


# --- Time

def test_the_server_keeps_the_time(ready_desk, clock):  # noqa: F811
    begin(ready_desk)
    assert "Ends at 19:00. 1 h left" in words(ready_desk.get("/mocks/1"))
    clock.time += timedelta(minutes=25)
    page = ready_desk.get("/mocks/1")
    assert "35 min left" in words(page) and 'http-equiv="refresh" content="2101"' in page.text
    assert "Your mock FT-I is running. It ends at 19:00." in words(ready_desk.get("/"))
    clock.time += timedelta(minutes=40)
    page = ready_desk.get("/mocks/1")
    assert "Time is over" in words(page) and "http-equiv" not in page.text


def test_no_answer_is_shown_before_handing_in(ready_desk):
    begin(ready_desk)
    page = ready_desk.get("/mocks/1").text
    assert "A one" in page and "Secret of" not in page and "Point of" not in page
    assert mark(ready_desk, 4, 4, 8, 8, None).status_code == 409
    ready_desk.post("/mocks/1/hand-in")
    page = ready_desk.get("/mocks/1").text
    assert "Secret of A one" in page and "Point of B three" in page


def test_forgetting_to_hand_in_does_not_count_as_studying(ready_desk, config, clock):  # noqa: F811
    begin(ready_desk)
    clock.time += timedelta(hours=9)
    ready_desk.post("/mocks/1/hand-in")
    mark(ready_desk, 4, 4, 8, 8, None)
    assert sum(r[0] for r in run(config, "SELECT minutes FROM topic_check")) == 60


# --- The result

def test_the_result_has_score_target_reasons_and_topics(ready_desk, config, clock):  # noqa: F811
    scheme(ready_desk)
    begin(ready_desk)
    clock.time += timedelta(minutes=48)
    ready_desk.post("/mocks/1/hand-in")
    topics = [r[0] for r in run(config, "SELECT topic FROM mock_question ORDER BY position")]
    assert topics == ["Kinds of leaf", "Drying", "Kinds of leaf", "Drying", "Kinds of leaf"]
    assert mark(ready_desk, 4, 1, 8, "3.5", None).status_code == 303
    page = words(ready_desk.get("/mocks/1"))
    # Twice 4 and twice 8 marks; 91% of 24 is 21.84.
    assert "16.5 of 24" in page and "The target is 22, so you are 5.5 below" in page
    assert "Forgot a step 7.5" in page and "Weakest topics Drying 4.5 of 12 Kinds of leaf 12 of 12" in page
    assert sorted(run(config, "SELECT topic_id, result, minutes FROM topic_check")) == [
        (LEAF, "solid", 24), (DRYING, "weak", 24)]
    assert run(config, "SELECT score FROM mark_component WHERE score IS NOT NULL") == []
    assert "Solid, tested" in words(ready_desk.get(f"/topics/{LEAF}"))
    assert "2 questions to try again" in words(ready_desk.get("/courses"))


@pytest.mark.parametrize("scores, problem", [
    ((4, 4, 8, 8, 8), "only 2 of 3 questions count. Leave 1 empty"), ((5, 4, 8, 8, None), "Question 1 is worth 4"),
    (("x", 4, 8, 8, None), "Question 1 must be a number")])
def test_wrong_marks_are_named_and_nothing_is_saved(ready_desk, config, scores, problem):
    begin(ready_desk)
    ready_desk.post("/mocks/1/hand-in")
    response = mark(ready_desk, *scores)
    assert response.status_code == 400 and problem in words(response)
    assert run(config, "SELECT * FROM topic_check") == []


def test_lost_marks_need_a_reason(ready_desk):
    begin(ready_desk)
    ready_desk.post("/mocks/1/hand-in")
    response = mark(ready_desk, 4, 2, 8, 8, None, reasons="")
    assert response.status_code == 400 and "Question 2: say where the marks went" in words(response)


def test_marking_twice_changes_nothing(ready_desk, config):
    begin(ready_desk)
    ready_desk.post("/mocks/1/hand-in")
    mark(ready_desk, 4, 4, 8, 8, None)
    assert mark(ready_desk, 0, 0, 0, 0, None).status_code == 303
    assert run(config, "SELECT score FROM mock_question WHERE position = 1") == [("4",)]


def test_a_mock_can_be_given_up(ready_desk, config):
    begin(ready_desk)
    assert ready_desk.post("/mocks/1/stop").status_code == 303
    assert run(config, "SELECT * FROM mock_question") == run(config, "SELECT * FROM attempt") == []


def test_trying_a_question_alone_does_not_open_the_mock(ready_desk):
    begin(ready_desk)
    place = ready_desk.post("/questions/1/try").headers["location"]
    assert place == "/attempts/6"
    assert ready_desk.get("/attempts/1").headers["location"] == "/mocks/1"
    assert ready_desk.post("/attempts/1/submit").status_code == 409


def test_deleting_the_pattern_or_a_question_keeps_the_result(ready_desk):
    begin(ready_desk)
    ready_desk.post("/mocks/1/hand-in")
    mark(ready_desk, 4, 4, 8, 8, None)
    ready_desk.post("/mocks/patterns/1/delete")
    ready_desk.post("/questions/1/delete")
    assert "24 of 24" in words(ready_desk.get("/mocks/1")) and "24 of 24" in words(ready_desk.get("/mocks"))


def test_unknown_mocks_are_not_found(desk):  # noqa: F811
    assert desk.get("/mocks/9").status_code == 404
    assert desk.get("/mocks/new?pattern=9&course=ex1-tea").status_code == 404
    assert desk.post("/mocks/9/hand-in").status_code == 404
