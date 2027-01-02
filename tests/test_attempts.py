"""Trying questions, alone and in a sitting. Nothing of the answer may be sent too early."""

from datetime import timedelta

import pytest

from exam_desk import db, plan
from tests.test_pages import words
from tests.test_questions import ONE, PLAIN, UNIT, pictures, save
from tests.test_sitting import begin, clock, desk, noted, step  # noqa: F401 (fixtures)
from tests.test_today import DRYING, LEAF, run

SECRETS = ("Air moves", "Air enters", "slows it", "rack-answer", "Arrows showing")
GOOD = {"said": "full", "key": ["1", "2"], "minutes": "9"}


@pytest.fixture
def asked(desk, config):  # noqa: F811
    pictures(config)
    assert save(desk).headers["location"].endswith("saved=1")
    return desk


def attempt(client, question=1):
    response = client.post(f"/questions/{question}/try")
    assert response.status_code == 303
    return response.headers["location"]


def answer_picture(config):
    return run(config, "SELECT id FROM question_image WHERE side = 'answer'")[0][0]


# --- The answer stays closed

def test_nothing_of_the_answer_is_sent_before_submitting(asked, config):
    place = attempt(asked)
    page = asked.get(place).text
    assert "Explain how this rack" in page and not [s for s in SECRETS if s in page]
    picture = f"{place}/images/{answer_picture(config)}"
    assert picture not in page and asked.get(picture).status_code == 404
    asked.post(f"{place}/submit", data={"written": "Warm air"})
    page = asked.get(place).text
    assert not [s for s in SECRETS if s not in page and s != "rack-answer"] and "Warm air" in page
    assert picture in page and asked.get(picture).status_code == 200


def test_nothing_of_the_answer_is_sent_while_recalling(asked, config):
    place = begin(asked, DRYING)
    step(asked, place, "recall")
    page = asked.get(place).text
    assert "Explain how this rack" in page and not [s for s in SECRETS if s in page]
    assert asked.get(f"/attempts/1/images/{answer_picture(config)}").status_code == 404
    step(asked, place, "compare")
    assert "Air enters below" in asked.get(place).text
    assert asked.get(f"/attempts/1/images/{answer_picture(config)}").status_code == 200


def test_a_picture_of_another_question_is_refused(asked, config):
    save(asked, PLAIN)
    place = attempt(asked, 2)
    asked.post(f"{place}/submit")
    assert asked.get(f"{place}/images/{answer_picture(config)}").status_code == 404


def test_the_result_cannot_be_saved_before_submitting(asked):
    assert asked.post(f"{attempt(asked)}/finish", data=GOOD).status_code == 409


def test_what_was_written_cannot_be_changed_after_seeing_the_answer(asked, config):
    place = attempt(asked)
    asked.post(f"{place}/submit", data={"written": "first"})
    asked.post(f"{place}/submit", data={"written": "better"})
    assert run(config, "SELECT written FROM attempt") == [("first",)]


# --- Results and ratings

@pytest.mark.parametrize("said, had, points, result", [
    ("full", 2, 2, "full"), ("full", 1, 2, "partial"), ("partial", 2, 2, "partial"), ("full", 0, 2, "failed"),
    ("failed", 2, 2, "failed"), ("full", 0, 0, "full"), ("partial", 0, 0, "partial")])
def test_the_ticks_limit_what_you_say(said, had, points, result):
    assert plan.judge(said, had, points) == result


@pytest.mark.parametrize("result, wish, rating", [
    ("full", None, "solid"), ("partial", None, "shaky"), ("failed", None, "weak"),
    ("full", "weak", "weak"), ("partial", "solid", "shaky"), ("failed", "solid", "weak")])
def test_a_rating_can_be_lowered_but_not_raised(result, wish, rating):
    assert plan.rate_question(result, wish) == rating


@pytest.mark.parametrize("data, result, rating", [
    (GOOD, "full", "solid"), ({**GOOD, "key": ["1"], "reason": "forgot a step"}, "partial", "shaky"),
    ({"said": "failed", "reason": "not known", "minutes": "9"}, "failed", "weak"),
    ({**GOOD, "wish": "shaky"}, "full", "shaky")])
def test_an_attempt_rates_its_topic(asked, config, data, result, rating):
    place = attempt(asked)
    asked.post(f"{place}/submit")
    assert asked.post(f"{place}/finish", data=data).headers["location"] == "/?saved=1"
    assert run(config, "SELECT result, minutes FROM attempt") == [(result, 9)]
    assert run(config, "SELECT topic_id, result, minutes FROM topic_check") == [(DRYING, rating, 9)]


def test_lost_marks_need_a_reason_and_ticks_are_kept(asked, config):
    place = attempt(asked)
    asked.post(f"{place}/submit")
    response = asked.post(f"{place}/finish", data={**GOOD, "key": ["2"]})
    assert response.status_code == 400 and "Say where the marks went. Not every key point" in words(response)
    assert 'value="2" checked' in response.text and run(config, "SELECT result FROM attempt") == [(None,)]
    assert asked.post(f"{place}/finish", data={"minutes": "5"}).status_code == 400


def test_a_double_tap_saves_one_result(asked, config):
    place = attempt(asked)
    asked.post(f"{place}/submit")
    assert [asked.post(f"{place}/finish", data=GOOD).headers["location"] for _ in range(2)] == ["/?saved=1"] * 2
    assert run(config, "SELECT count(*) FROM topic_check") == [(1,)]


def test_a_question_without_a_topic_takes_time_but_gives_no_rating(asked, config):
    save(asked, PLAIN)
    place = attempt(asked, 2)
    asked.post(f"{place}/submit")
    assert "Answer missing" in words(asked.get(place))
    assert asked.post(f"{place}/finish", data={"said": "full", "minutes": "7"}).headers["location"] == place
    assert run(config, "SELECT * FROM topic_check") == []
    assert "Done today: 1 sitting, 7 minutes" in words(asked.get("/"))


def test_an_attempt_can_be_stopped(asked, config):
    place = attempt(asked)
    assert attempt(asked) == place  # trying again goes on with it
    asked.post(f"{place}/stop")
    assert run(config, "SELECT * FROM attempt") == []


# --- In a sitting

def finish(client, place, **data):
    return client.post(f"{place}/finish", data={"minutes": "12", **data})


def test_one_sitting_gives_one_rating_from_its_question(asked, config):
    place = begin(asked, DRYING)
    step(asked, place, "recall")
    step(asked, place, "compare", recalled="warm air rises")
    response = finish(asked, place, said="partial", key=["1"], reason="careless slip")
    assert response.headers["location"] == "/?saved=1"
    assert run(config, "SELECT result FROM topic_check") == [("shaky",)]
    assert run(config, "SELECT result, reason, written, minutes, check_id FROM attempt") == [
        ("partial", "careless slip", "warm air rises", 12, 1)]


def test_a_sitting_asks_for_the_reason_too(asked, config):
    place = begin(asked, DRYING)
    step(asked, place, "recall")
    step(asked, place, "compare")
    assert finish(asked, place, said="failed").status_code == 400
    assert run(config, "SELECT * FROM topic_check") == []
    assert finish(asked, place, said="failed", reason="misread").status_code == 303


def test_taking_the_rating_back_removes_the_attempt(asked, config):
    place = begin(asked, DRYING)
    step(asked, place, "recall")
    step(asked, place, "compare")
    finish(asked, place, **{"said": "full", "key": ["1", "2"]})
    asked.post("/checks/1/delete")
    assert run(config, "SELECT * FROM attempt") == [] and run(config, "SELECT * FROM sitting") == []


def test_without_a_question_it_says_so_and_works_as_before(asked):
    assert "No question on this topic yet" in words(asked.get(f"/topics/{LEAF}"))
    place = begin(asked, LEAF)
    step(asked, place, "recall")
    assert "The app has none on this topic yet" in words(asked.get(place))
    step(asked, place, "compare")
    assert finish(asked, place, result="solid").status_code == 303


def test_a_known_topic_starts_with_its_question(asked):
    asked.post(f"/topics/{DRYING}/check", data={"result": "shaky", "minutes": "5", "form_id": "form-abc"})
    assert "Explain how this rack" in asked.get(begin(asked, DRYING)).text


# --- Which question comes next

def test_never_tried_then_failed_then_the_oldest(asked, config, clock):  # noqa: F811
    from exam_desk.pages.attempts import questions_on

    text = "".join(ONE.replace("Explain how", f"Say {n} how") for n in (2, 3, 4))
    save(asked, text)

    def order():
        with db.open_db(config.db_path) as con:
            return [q["id"] for q in questions_on(con, DRYING)]

    assert order() == [1, 2, 3, 4]
    for question, said in ((1, "full"), (2, "failed"), (3, "partial")):
        clock.time += timedelta(minutes=10)
        place = attempt(asked, question)
        asked.post(f"{place}/submit")
        ticks = [str(r[0]) for r in run(config, "SELECT id FROM key_point WHERE question_id = ?", question)]
        asked.post(f"{place}/finish", data={
            "said": said, "minutes": "3", "reason": "not known",
            "key": {"full": ticks, "partial": ticks[:1], "failed": []}[said]})
    assert order() == [4, 2, 1, 3]
    page = words(asked.get(f"/topics/{DRYING}"))
    assert "4 questions on this topic, 1 never tried" in page
    assert "Last time: a part" in words(asked.get(f"/units/{UNIT}/questions"))


def test_questions_marked_wrong_are_not_asked(asked, config):
    run(config, "UPDATE question SET wrong_reason = 'Misprint'")
    assert "No question on this topic yet" in words(asked.get(f"/topics/{DRYING}"))


def test_unknown_attempts_are_not_found(asked):
    assert asked.get("/attempts/9").status_code == 404
    assert asked.post("/questions/9/try").status_code == 404
    assert asked.get("/attempts/9/images/1").status_code == 404
