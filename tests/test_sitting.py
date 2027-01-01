"""One sitting: read, recall, compare. "Today" is 10 January 2030, the clock starts at 18:00."""

from datetime import datetime, timedelta

import pytest

from exam_desk import db
from tests.test_pages import words
from tests.test_today import DRYING, LEAF, run

SECRET, OTHER = "Green leaves are not oxidised", "Black leaves are"
NOTES = f"# Summary\n\n## Kinds of leaf\n{SECRET}. [tea.pdf p. 3]\n\n{OTHER}. [tea.pdf p. 4]\n"


class Clock:
    def __init__(self):
        self.time = datetime(2030, 1, 10, 18, 0)

    def __call__(self):
        return self.time


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def desk(make_client, example, clock):
    client = make_client(now=clock)
    client.post("/login", data={"access_key": "right-key"})
    return client


@pytest.fixture
def noted(desk):
    assert desk.post("/units/ex1-tea-u1/import", data={"text": NOTES}).status_code == 303
    return desk


def begin(client, topic=LEAF):
    response = client.post(f"/topics/{topic}/start")
    assert response.status_code == 303
    return response.headers["location"]


def step(client, place, to, **data):
    assert client.post(f"{place}/step", data={"to": to, **data}).status_code == 303


def ids(config):
    return [r[0] for r in run(config, "SELECT id FROM note_point ORDER BY id")]


def test_the_notes_are_there_to_read_and_gone_while_recalling(noted):
    place = begin(noted)
    assert SECRET in noted.get(place).text
    step(noted, place, "recall")
    hidden = noted.get(place)
    assert SECRET not in hidden.text and OTHER not in hidden.text and "tea.pdf" not in hidden.text
    assert "Your notes hold 2 points" in words(hidden)
    step(noted, place, "compare", recalled="Green ones, I think")
    shown = noted.get(place).text
    assert SECRET in shown and "Green ones, I think" in shown


@pytest.mark.parametrize("count, solved, result", [
    (2, True, "solid"), (2, False, "shaky"), (1, False, "shaky"), (0, True, "shaky"), (0, False, "weak")])
def test_the_ticks_give_the_rating(noted, config, clock, count, solved, result):
    place = begin(noted)
    step(noted, place, "compare")
    data = {"minutes": "17", "had": ids(config)[:count], **({"solved": "yes"} if solved else {})}
    response = noted.post(f"{place}/finish", data=data)
    assert response.headers["location"] == "/?saved=1"
    assert run(config, "SELECT topic_id, result, minutes FROM topic_check") == [(LEAF, result, 17)]
    assert f"Kinds of leaf: {result}." in words(noted.get("/?saved=1"))


def test_the_minutes_are_timed(noted, clock):
    place = begin(noted)
    clock.time += timedelta(minutes=23)
    step(noted, place, "compare")
    page = noted.get(place)
    assert 'value="23"' in page.text and "until 18:20" in words(page)


def test_missed_points_come_first_the_next_time(noted, config):
    place, (first, _) = begin(noted), ids(config)
    step(noted, place, "compare")
    noted.post(f"{place}/finish", data={"minutes": "5", "had": [first]})
    assert "1 missed point comes first" in words(noted.get("/?saved=1"))
    assert "You missed 1 point last time" in words(noted.get(f"/topics/{LEAF}"))
    place = begin(noted)
    step(noted, place, "read")
    html = noted.get(place).text
    assert html.index(OTHER) < html.index(SECRET) and html.count("Missed last time") == 1


def test_a_known_topic_starts_with_recall(noted):
    noted.post(f"/topics/{LEAF}/check", data={"result": "solid", "minutes": "5", "form_id": "form-abc"})
    assert SECRET not in noted.get(begin(noted)).text


def test_an_unfinished_sitting_waits_on_the_today_page(noted, config):
    place = begin(noted)
    step(noted, place, "recall", recalled="half a thought")
    page = noted.get("/")
    assert "Kinds of leaf is not finished. You were at: recall" in words(page) and f'href="{place}"' in page.text
    assert begin(noted) == place  # starting again goes on with it
    assert "half a thought" in noted.get(place).text
    assert noted.post(f"{place}/stop").status_code == 303
    assert "is not finished" not in words(noted.get("/"))
    assert run(config, "SELECT count(*) FROM topic_check") == [(0,)]


def test_without_notes_you_choose_the_rating(desk, config):
    place = begin(desk, DRYING)
    assert "You have no notes on this topic" in words(desk.get(place))
    step(desk, place, "compare")
    assert desk.post(f"{place}/finish", data={"minutes": "5"}).status_code == 409
    assert desk.post(f"{place}/finish", data={"minutes": "5", "result": "shaky"}).status_code == 303
    assert run(config, "SELECT result FROM topic_check") == [("shaky",)]


def test_it_is_finished_once_and_not_early_or_with_foreign_points(noted, config):
    place = begin(noted)
    done = {"minutes": "5"}
    assert noted.post(f"{place}/finish", data=done).status_code == 409  # still reading
    step(noted, place, "compare")
    assert noted.post(f"{place}/finish", data={**done, "had": ["999"]}).status_code == 409
    assert noted.post(f"{place}/finish", data=done).headers["location"] == "/?saved=1"
    assert noted.post(f"{place}/finish", data=done).headers["location"] == "/?saved=1"  # a double tap
    assert noted.post(f"{place}/step", data={"to": "read"}).status_code == 409
    assert noted.get(place).headers["location"] == f"/topics/{LEAF}"
    assert run(config, "SELECT count(*) FROM topic_check") == [(1,)]


def test_taking_the_rating_back_forgets_what_was_missed(noted, config):
    place = begin(noted)
    step(noted, place, "compare")
    noted.post(f"{place}/finish", data={"minutes": "5"})
    assert run(config, "SELECT count(*) FROM missed_point") == [(2,)]
    assert noted.post("/checks/1/delete").status_code == 303
    assert run(config, "SELECT count(*) FROM missed_point") == [(0,)]
    assert run(config, "SELECT count(*) FROM sitting") == [(0,)]


def test_a_note_can_be_deleted_after_it_was_missed(noted, config):
    place = begin(noted)
    step(noted, place, "compare")
    noted.post(f"{place}/finish", data={"minutes": "5"})
    assert noted.post(f"/points/{ids(config)[0]}/delete").status_code == 303
    assert run(config, "SELECT count(*) FROM missed_point") == [(1,)]


def test_unknown_sittings_are_not_found(desk):
    assert desk.get("/sittings/9").status_code == 404
    assert desk.post("/sittings/9/step", data={"to": "read"}).status_code == 404
    assert desk.post("/topics/none/start").status_code == 404


def test_typed_text_is_shown_as_text(noted):
    place = begin(noted)
    step(noted, place, "compare", recalled="<script>alert(1)</script>")
    assert "<script" not in noted.get(place).text


def test_today_shows_the_last_seven_days(noted, config):
    with db.open_db(config.db_path) as con:
        con.executemany("INSERT INTO topic_check (topic_id, checked_on, result, minutes) VALUES (?, ?, ?, ?)", [
            (LEAF, "2030-01-02", "weak", 30), (LEAF, "2030-01-04", "solid", 25), (DRYING, "2030-01-10", "weak", 20)])
    page = words(noted.get("/"))
    assert "Last seven days 45 min 30 min the week before. 1 solid topic , 0 a week ago." in page.replace(" ,", " ,")
