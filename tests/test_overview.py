"""The sums behind the home page, without web or database."""

from datetime import date
from fractions import Fraction as F

import pytest

from exam_desk import overview
from exam_desk.overview import Course, Unit, Window

FT1 = Window("FT-I", date(2030, 1, 25), date(2030, 2, 3))
FT2 = Window("FT-II", date(2030, 2, 22), date(2030, 3, 2))
EXAMS = Window("Exams", date(2030, 5, 12), None)
ALL = [FT1, FT2, EXAMS]


@pytest.mark.parametrize("today, state, window, days", [
    (date(2029, 12, 30), "ahead", FT1, 26),
    (date(2030, 1, 24), "ahead", FT1, 1),
    (date(2030, 1, 25), "now", FT1, 0),
    (date(2030, 2, 3), "now", FT1, 0),
    (date(2030, 2, 4), "ahead", FT2, 18),
    (date(2030, 5, 12), "now", EXAMS, 0),
    (date(2030, 6, 1), "now", EXAMS, 0),  # no end date is known, so do not claim it is over
])
def test_countdown(today, state, window, days):
    assert overview.countdown(today, ALL) == (state, window, days)


def test_countdown_when_all_is_over_or_unknown():
    assert overview.countdown(date(2030, 4, 1), [FT1, FT2]).state == "over"
    assert overview.countdown(date(2030, 4, 1), []).state == "unknown"


def test_the_order_of_the_dates_in_the_file_does_not_matter():
    assert overview.countdown(date(2030, 1, 1), [EXAMS, FT2, FT1]).window == FT1


def test_dates_are_in_order_and_say_what_is_past_and_next():
    dates = overview.dates(date(2030, 2, 10), [EXAMS, FT2, FT1])
    assert dates == [(FT1, True, False), (FT2, False, True), (EXAMS, False, False)]


def test_a_test_that_is_on_now_is_next_and_not_past():
    assert overview.dates(date(2030, 1, 28), ALL)[0] == (FT1, False, True)
    # The last day of the exams is unknown, so they are never called past.
    assert overview.dates(date(2030, 8, 1), ALL)[2] == (EXAMS, False, True)


def test_no_dates():
    assert overview.dates(date(2030, 1, 1), []) == []


def course(name, credits, started):
    """`started` like "110": two units started, one not."""
    return Course(name, credits, [Unit(f"{name}-u{n}", s == "1") for n, s in enumerate(started, 1)])


def test_study_order_puts_the_most_credits_not_started_first():
    courses = [course("a", 4, "11100"), course("b", 4, "11000"), course("c", 3, "00000")]
    # Not started: a 1.6, b 2.4, c 3 credits.
    assert overview.study_order(courses) == [("c", "c-u1", 5), ("b", "b-u3", 3), ("a", "a-u4", 2)]


def test_study_order_takes_the_first_unit_not_started():
    assert overview.study_order([course("a", 4, "10110")]) == [("a", "a-u2", 2)]


def test_study_order_keeps_the_order_of_the_file_when_equal():
    order = overview.study_order([course("a", 4, "00"), course("b", 4, "00000")])
    assert [n.course for n in order] == ["a", "b"]


def test_study_order_leaves_out_finished_courses_and_missing_unit_lists():
    assert overview.study_order([course("a", 4, "11"), course("b", 3, "")]) == []


def test_study_order_still_works_without_credits():
    assert overview.study_order([course("a", None, "0")])[0].unit == "a-u1"


def test_progress_is_weighted_and_leaves_out_what_is_unknown():
    progress = overview.progress([
        course("a", 4, "11100"), course("b", 4, "11000"), course("c", 4, "11100"),
        course("d", 3, ""), course("e", 0, "")])
    assert (progress.started, progress.known, progress.unknown) == (F("6.4"), 12, 3)
    assert progress.percent == 53


def test_progress_reaches_100_only_when_all_is_started():
    assert overview.progress([course("a", 4, "1" * 199 + "0")]).percent == 99
    assert overview.progress([course("a", 4, "11")]).percent == 100


def test_progress_without_any_unit_list_is_missing_not_zero():
    assert overview.progress([course("a", 4, "")]).percent is None
