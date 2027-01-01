"""Your time: weekdays, days off, one more topic, and yesterday. Today is Thursday, 10 January 2030."""

import pytest

from tests.test_pages import words
from tests.test_today import DRYING, LEAF, rate, run

WEEK = ["", "", "", "20", "", "0", ""]


def test_weekdays_have_their_own_minutes(owner, example):
    assert owner.post("/plan/week", data={"minutes": WEEK}).status_code == 303
    page = words(owner.get("/"))
    assert "20 of 20 minutes planned" in page and "Today has its own time" in page
    assert "your days until then, without 4 days off, give" in page  # four Saturdays
    assert 'value="20"' in owner.get("/plan").text


@pytest.mark.parametrize("week", [[], ["45"] * 6, ["x"] + [""] * 6, ["601"] + [""] * 6, ["-5"] + [""] * 6])
def test_a_wrong_week_saves_nothing(owner, example, config, week):
    assert owner.post("/plan/week", data={"minutes": week}).status_code == 400
    assert run(config, "SELECT * FROM setting WHERE key LIKE 'minutes_%'") == []


def test_a_day_off_rests_and_can_still_be_used(owner, example, config):
    owner.post("/plan/days", data={"first": "2030-01-10", "last": "2030-01-12", "note": "Hackathon"})
    page = words(owner.get("/"))
    assert "Day off" in page and "Start, about" not in page
    assert "10 January to 12 January Hackathon" in words(owner.get("/plan"))
    assert owner.post("/plan/more").status_code == 303
    assert "20 of 20 minutes planned" in words(owner.get("/"))
    assert "11 January to 12 January" in words(owner.get("/plan"))


def test_days_off_can_be_removed(owner, example, config):
    owner.post("/plan/days", data={"first": "2030-01-20", "last": "2030-01-21"})
    owner.post("/plan/days/delete", data={"first": "2030-01-20", "last": "2030-01-21"})
    assert run(config, "SELECT * FROM day_plan") == []


@pytest.mark.parametrize("data", [
    {}, {"first": "soon"}, {"first": "2030-01-09"}, {"first": "2030-01-20", "last": "2030-01-19"},
    {"first": "2030-01-20", "last": "2031-01-19"}])
def test_wrong_days_off_save_nothing(owner, example, config, data):
    assert owner.post("/plan/days", data=data).status_code == 400
    assert run(config, "SELECT * FROM day_plan") == []


def test_one_more_topic_leaves_the_daily_setting_alone(owner, example, config):
    owner.post("/plan/minutes", data={"minutes": "20"})
    rate(owner, LEAF)
    page = words(owner.get("/"))
    assert "Done for today" in page and "One more topic, about 20 minutes" in page
    owner.post("/plan/more")
    assert f'action="/topics/{DRYING}/start"' in owner.get("/").text
    assert run(config, "SELECT value FROM setting WHERE key = 'daily_minutes'") == [("20",)]
    assert run(config, "SELECT day, minutes FROM day_plan") == [("2030-01-10", 40)]


def test_one_more_does_nothing_while_the_day_is_not_done(owner, example, config):
    owner.post("/plan/more")
    assert run(config, "SELECT * FROM day_plan") == []


def test_a_sitting_of_yesterday_can_be_added(owner, example, config):
    data = {"result": "solid", "minutes": "25", "form_id": "form-abc", "day": "yesterday"}
    response = owner.post(f"/topics/{LEAF}/check", data=data)
    assert run(config, "SELECT checked_on FROM topic_check") == [("2030-01-09",)]
    page = words(owner.get(response.headers["location"]))
    assert "saved for yesterday" in page and "Done today" not in page
    assert owner.post(f"/topics/{LEAF}/check", data={**data, "day": "last week"}).status_code == 422


def test_times_say_if_they_are_estimates(owner, example, config):
    assert "estimates until you have 5 sittings" in words(owner.get("/"))
    assert "an estimate" in words(owner.get(f"/topics/{DRYING}"))
